/**
 * Moldy Bridge Skill for OpenClaw
 *
 * This skill bridges the Moldy orchestrator (via Redis) to OpenClaw.
 * It listens for messages on Redis streams and uses OpenClaw CLI to process them.
 */

import Redis from 'ioredis';
import { spawn, ChildProcess } from 'child_process';

// Configuration from environment
const AGENT_ID = process.env.AGENT_ID || 'unknown';
const AGENT_NAME = process.env.AGENT_NAME || 'unknown';
const AGENT_ROLE = process.env.AGENT_ROLE || 'You are a helpful assistant.';
const REDIS_URL = process.env.REDIS_URL || 'redis://localhost:6379';
const GATEWAY_PORT = process.env.GATEWAY_PORT || '18789';

// Redis stream names
const MESSAGE_STREAM = `moldy:agent:${AGENT_ID}:messages`;
const RESPONSE_STREAM = `moldy:agent:${AGENT_ID}:responses`;
const CONSUMER_GROUP = `agent-${AGENT_ID}`;
const CONSUMER_NAME = `skill-${AGENT_ID}`;

// Types
interface RedisMessage {
  id: string;
  content: string;
  metadata?: string;
}

class MoldyBridgeSkill {
  private redis: Redis;
  private running = true;
  private gatewayProcess: ChildProcess | null = null;

  constructor() {
    this.redis = new Redis(REDIS_URL);
  }

  async start(): Promise<void> {
    console.log('=== Moldy Bridge Skill ===');
    console.log(`Agent ID: ${AGENT_ID}`);
    console.log(`Agent Name: ${AGENT_NAME}`);
    console.log(`Redis URL: ${REDIS_URL}`);

    // Start OpenClaw Gateway (needed for browser tool and other gateway-dependent tools)
    await this.startGateway();

    // Initialize Redis consumer group
    await this.initConsumerGroup();

    // Publish ready status
    await this.publishStatus('ready');

    // Start message loop
    await this.messageLoop();
  }

  private async startGateway(): Promise<void> {
    console.log(`[Skill] Starting OpenClaw Gateway on port ${GATEWAY_PORT}...`);

    this.gatewayProcess = spawn('openclaw', [
      'gateway', 'run',
      '--port', GATEWAY_PORT,
      '--allow-unconfigured',
      '--verbose',
    ], {
      stdio: ['ignore', 'pipe', 'pipe'],
      env: process.env,
    });

    this.gatewayProcess.stdout?.on('data', (data) => {
      console.log(`[Gateway] ${data.toString().trim()}`);
    });

    this.gatewayProcess.stderr?.on('data', (data) => {
      console.error(`[Gateway] ${data.toString().trim()}`);
    });

    this.gatewayProcess.on('close', (code) => {
      console.log(`[Gateway] Process exited with code ${code}`);
      if (this.running && code !== 0) {
        console.log('[Skill] Gateway crashed, restarting in 5s...');
        setTimeout(() => this.startGateway(), 5000);
      }
    });

    // Wait for gateway to be ready
    await new Promise((resolve) => setTimeout(resolve, 2000));
    console.log('[Skill] OpenClaw Gateway started');
  }

  private async initConsumerGroup(): Promise<void> {
    try {
      await this.redis.xgroup('CREATE', MESSAGE_STREAM, CONSUMER_GROUP, '0', 'MKSTREAM');
      console.log(`[Skill] Created consumer group ${CONSUMER_GROUP}`);
    } catch (err: unknown) {
      if (err instanceof Error && err.message.includes('BUSYGROUP')) {
        console.log(`[Skill] Consumer group ${CONSUMER_GROUP} already exists`);
      } else {
        throw err;
      }
    }
  }

  private async publishStatus(status: string): Promise<void> {
    await this.redis.publish(
      'moldy:agent:status',
      JSON.stringify({
        agent_id: AGENT_ID,
        agent_name: AGENT_NAME,
        status,
        timestamp: new Date().toISOString(),
      })
    );
  }

  private async runOpenClaw(message: string): Promise<string> {
    return new Promise((resolve, reject) => {
      console.log(`[Skill] Running OpenClaw agent for message: ${message.substring(0, 50)}...`);

      const args = [
        'agent',
        '--local',
        '--message', message,
        '--session-id', AGENT_ID,
        '--json',
      ];

      // Note: OpenClaw agent doesn't support custom system prompts directly,
      // it uses agent configurations. The role is passed via AGENT_ROLE env var
      // but not used in CLI args.

      const proc = spawn('openclaw', args, {
        env: process.env,
        stdio: ['ignore', 'pipe', 'pipe'],
      });

      let stdout = '';
      let stderr = '';

      proc.stdout.on('data', (data) => {
        stdout += data.toString();
      });

      proc.stderr.on('data', (data) => {
        stderr += data.toString();
      });

      proc.on('close', (code) => {
        if (code !== 0) {
          console.error(`[Skill] OpenClaw exited with code ${code}`);
          console.error(`[Skill] stderr: ${stderr}`);
          reject(new Error(`OpenClaw exited with code ${code}: ${stderr}`));
          return;
        }

        // Try to parse JSON output
        try {
          // Look for JSON in the output (might have other text)
          const jsonMatch = stdout.match(/\{[\s\S]*\}/);
          if (jsonMatch) {
            const response = JSON.parse(jsonMatch[0]);
            // Extract text from payloads
            if (response.payloads && Array.isArray(response.payloads)) {
              const text = response.payloads
                .map((p: { text?: string }) => p.text || '')
                .filter(Boolean)
                .join('\n');
              resolve(text || 'No response');
            } else if (response.text) {
              resolve(response.text);
            } else {
              resolve(stdout.trim() || 'No response');
            }
          } else {
            // No JSON, return raw output
            resolve(stdout.trim() || 'No response');
          }
        } catch {
          // JSON parse failed, return raw output
          resolve(stdout.trim() || 'No response');
        }
      });

      proc.on('error', (err) => {
        reject(err);
      });

      // Timeout after 5 minutes
      setTimeout(() => {
        proc.kill('SIGTERM');
        reject(new Error('OpenClaw timeout'));
      }, 300000);
    });
  }

  private async processMessage(streamId: string, data: RedisMessage): Promise<void> {
    const requestId = data.id || streamId;
    const content = data.content || '';

    console.log(`[Skill] Processing message ${requestId}: ${content.substring(0, 50)}...`);

    try {
      const responseText = await this.runOpenClaw(content);

      // Send response to Redis
      await this.redis.xadd(
        RESPONSE_STREAM,
        '*',
        'request_id', requestId,
        'content', responseText,
        'tool_calls', '[]',
        'metadata', JSON.stringify({ processed_at: new Date().toISOString() })
      );

      console.log(`[Skill] Response sent for ${requestId}`);
    } catch (err) {
      console.error(`[Skill] Error processing message:`, err);

      // Send error response
      await this.redis.xadd(
        RESPONSE_STREAM,
        '*',
        'request_id', requestId,
        'content', `Error: ${err instanceof Error ? err.message : 'Unknown error'}`,
        'tool_calls', '[]',
        'metadata', JSON.stringify({ error: true })
      );
    }
  }

  private async messageLoop(): Promise<void> {
    console.log(`[Skill] Listening for messages on ${MESSAGE_STREAM}...`);

    while (this.running) {
      try {
        // Read from stream with blocking
        const messages = await this.redis.xreadgroup(
          'GROUP', CONSUMER_GROUP, CONSUMER_NAME,
          'COUNT', '1',
          'BLOCK', '5000',
          'STREAMS', MESSAGE_STREAM, '>'
        ) as Array<[string, Array<[string, string[]]>]> | null;

        if (messages) {
          for (const [, streamMessages] of messages) {
            for (const [messageId, fields] of streamMessages) {
              // Convert fields array to object
              const data: Record<string, string> = {};
              for (let i = 0; i < fields.length; i += 2) {
                data[fields[i]] = fields[i + 1];
              }

              await this.processMessage(messageId, data as unknown as RedisMessage);

              // Acknowledge message
              await this.redis.xack(MESSAGE_STREAM, CONSUMER_GROUP, messageId);
            }
          }
        }
      } catch (err) {
        console.error('[Skill] Error in message loop:', err);
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
    }
  }

  async shutdown(): Promise<void> {
    console.log('[Skill] Shutting down...');
    this.running = false;
    await this.publishStatus('stopping');

    if (this.gatewayProcess) {
      this.gatewayProcess.kill('SIGTERM');
      this.gatewayProcess = null;
    }

    await this.redis.quit();
    console.log('[Skill] Shutdown complete');
  }
}

// Main
const skill = new MoldyBridgeSkill();

// Handle signals
process.on('SIGTERM', () => skill.shutdown());
process.on('SIGINT', () => skill.shutdown());

// Start
skill.start().catch((err) => {
  console.error('[Skill] Fatal error:', err);
  process.exit(1);
});
