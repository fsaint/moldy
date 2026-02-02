/**
 * Moldy-OpenClaw Bridge
 *
 * This script connects an OpenClaw agent instance to the Moldy orchestrator
 * via Redis Streams for message passing.
 */

const { spawn } = require('child_process');
const Redis = require('ioredis');

// Configuration from environment
const AGENT_ID = process.env.AGENT_ID || 'unknown';
const AGENT_NAME = process.env.AGENT_NAME || 'unknown';
const REDIS_URL = process.env.REDIS_URL || 'redis://localhost:6379';
const GATEWAY_PORT = process.env.GATEWAY_PORT || 18789;

// Redis stream names
const MESSAGE_STREAM = `moldy:agent:${AGENT_ID}:messages`;
const RESPONSE_STREAM = `moldy:agent:${AGENT_ID}:responses`;
const TOOL_CALL_STREAM = `moldy:agent:${AGENT_ID}:tool_calls`;
const CONSUMER_GROUP = `agent-${AGENT_ID}`;
const CONSUMER_NAME = `bridge-${AGENT_ID}`;

console.log(`[Bridge] Starting Moldy-OpenClaw bridge for agent ${AGENT_NAME} (${AGENT_ID})`);
console.log(`[Bridge] Redis URL: ${REDIS_URL}`);

// Create Redis clients
const redis = new Redis(REDIS_URL);
const subscriber = new Redis(REDIS_URL);

// OpenClaw Gateway process
let gatewayProcess = null;

/**
 * Start the OpenClaw Gateway
 */
async function startGateway() {
    console.log('[Bridge] Starting OpenClaw Gateway...');

    gatewayProcess = spawn('openclaw', ['gateway', '--port', GATEWAY_PORT.toString(), '--verbose'], {
        stdio: ['pipe', 'pipe', 'pipe'],
        env: { ...process.env }
    });

    gatewayProcess.stdout.on('data', (data) => {
        console.log(`[Gateway] ${data.toString().trim()}`);
    });

    gatewayProcess.stderr.on('data', (data) => {
        console.error(`[Gateway Error] ${data.toString().trim()}`);
    });

    gatewayProcess.on('close', (code) => {
        console.log(`[Gateway] Process exited with code ${code}`);
        if (code !== 0) {
            console.log('[Bridge] Gateway crashed, restarting in 5s...');
            setTimeout(startGateway, 5000);
        }
    });

    // Wait for gateway to be ready
    await new Promise(resolve => setTimeout(resolve, 2000));
    console.log('[Bridge] OpenClaw Gateway started');
}

/**
 * Execute an agent request via OpenClaw CLI
 */
async function executeAgentRequest(message) {
    return new Promise((resolve, reject) => {
        const args = [
            'agent',
            '--message', message,
            '--thinking', 'high',
            '--json'
        ];

        console.log(`[Bridge] Executing: openclaw ${args.join(' ')}`);

        const agentProcess = spawn('openclaw', args, {
            stdio: ['pipe', 'pipe', 'pipe'],
            env: { ...process.env }
        });

        let stdout = '';
        let stderr = '';

        agentProcess.stdout.on('data', (data) => {
            stdout += data.toString();
        });

        agentProcess.stderr.on('data', (data) => {
            stderr += data.toString();
        });

        agentProcess.on('close', (code) => {
            if (code === 0) {
                try {
                    // Try to parse JSON response
                    const response = JSON.parse(stdout);
                    resolve(response);
                } catch (e) {
                    // Return raw text if not JSON
                    resolve({ content: stdout.trim(), toolCalls: [] });
                }
            } else {
                reject(new Error(`Agent process exited with code ${code}: ${stderr}`));
            }
        });

        agentProcess.on('error', (err) => {
            reject(err);
        });
    });
}

/**
 * Process a message from the queue
 */
async function processMessage(messageId, data) {
    const requestId = data.id || messageId;
    const content = data.content || '';
    const metadata = JSON.parse(data.metadata || '{}');

    console.log(`[Bridge] Processing message ${requestId}: ${content.substring(0, 50)}...`);

    try {
        // Execute via OpenClaw
        const result = await executeAgentRequest(content);

        // Extract response content and tool calls
        const responseContent = result.content || result.response || result.text || 'No response';
        const toolCalls = result.toolCalls || result.tool_calls || [];

        // Log tool calls to security stream
        for (const toolCall of toolCalls) {
            await redis.xadd(TOOL_CALL_STREAM, '*', {
                tool_name: toolCall.name || toolCall.tool,
                input_data: JSON.stringify(toolCall.input || toolCall.arguments || {}),
                timestamp: new Date().toISOString()
            });
        }

        // Send response back
        await redis.xadd(RESPONSE_STREAM, '*', {
            request_id: requestId,
            content: responseContent,
            tool_calls: JSON.stringify(toolCalls),
            metadata: JSON.stringify({ ...metadata, processed_at: new Date().toISOString() })
        });

        console.log(`[Bridge] Response sent for ${requestId}`);

    } catch (error) {
        console.error(`[Bridge] Error processing message: ${error.message}`);

        // Send error response
        await redis.xadd(RESPONSE_STREAM, '*', {
            request_id: requestId,
            content: `Error: ${error.message}`,
            tool_calls: '[]',
            metadata: JSON.stringify({ error: true, error_message: error.message })
        });
    }
}

/**
 * Initialize consumer group
 */
async function initConsumerGroup() {
    try {
        await redis.xgroup('CREATE', MESSAGE_STREAM, CONSUMER_GROUP, '0', 'MKSTREAM');
        console.log(`[Bridge] Created consumer group ${CONSUMER_GROUP}`);
    } catch (err) {
        if (err.message.includes('BUSYGROUP')) {
            console.log(`[Bridge] Consumer group ${CONSUMER_GROUP} already exists`);
        } else {
            throw err;
        }
    }
}

/**
 * Main message processing loop
 */
async function messageLoop() {
    console.log(`[Bridge] Listening for messages on ${MESSAGE_STREAM}...`);

    while (true) {
        try {
            // Read from stream with blocking
            const messages = await redis.xreadgroup(
                'GROUP', CONSUMER_GROUP, CONSUMER_NAME,
                'COUNT', 1,
                'BLOCK', 5000,
                'STREAMS', MESSAGE_STREAM, '>'
            );

            if (messages) {
                for (const [stream, streamMessages] of messages) {
                    for (const [messageId, fields] of streamMessages) {
                        // Convert fields array to object
                        const data = {};
                        for (let i = 0; i < fields.length; i += 2) {
                            data[fields[i]] = fields[i + 1];
                        }

                        await processMessage(messageId, data);

                        // Acknowledge message
                        await redis.xack(MESSAGE_STREAM, CONSUMER_GROUP, messageId);
                    }
                }
            }
        } catch (error) {
            console.error(`[Bridge] Error in message loop: ${error.message}`);
            await new Promise(resolve => setTimeout(resolve, 1000));
        }
    }
}

/**
 * Publish agent status
 */
async function publishStatus(status) {
    await redis.publish('moldy:agent:status', JSON.stringify({
        agent_id: AGENT_ID,
        agent_name: AGENT_NAME,
        status: status,
        timestamp: new Date().toISOString()
    }));
}

/**
 * Graceful shutdown
 */
async function shutdown() {
    console.log('[Bridge] Shutting down...');

    await publishStatus('stopping');

    if (gatewayProcess) {
        gatewayProcess.kill('SIGTERM');
    }

    await redis.quit();
    await subscriber.quit();

    console.log('[Bridge] Shutdown complete');
    process.exit(0);
}

// Handle signals
process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);

/**
 * Main entry point
 */
async function main() {
    try {
        // Start OpenClaw Gateway
        await startGateway();

        // Initialize Redis consumer group
        await initConsumerGroup();

        // Publish ready status
        await publishStatus('ready');

        // Start message processing loop
        await messageLoop();

    } catch (error) {
        console.error(`[Bridge] Fatal error: ${error.message}`);
        await publishStatus('error');
        process.exit(1);
    }
}

main();
