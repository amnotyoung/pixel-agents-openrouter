/**
 * OpenRouter Agents provider.
 *
 * A hooks-only provider for arbitrary OpenRouter-backed multi-agent programs
 * (e.g. the 민원 초안 멀티에이전트 Python script). Unlike Claude Code, there is
 * no CLI binary and no transcript file: the agent program itself POSTs hook
 * events to `/api/hooks/openrouter` (see `claude-hook.ts` for the discovery+POST
 * pattern it mirrors). This provider only normalizes those events.
 *
 * The event wire-shape is intentionally Claude-compatible (`hook_event_name`,
 * `tool_name`, `tool_input`, `session_id`, `cwd`) so `normalizeHookEvent` stays a
 * thin copy of the Claude one. Tool names are free-form — the webview picks the
 * reading vs typing animation purely from `readingTools` below, so a program can
 * send any tool name (`analyze`, `draft`, ...) and control the animation here.
 */

import type { AgentEvent, HookProvider } from '../../../../../core/src/provider.js';

// ── formatToolStatus: maps this program's tool names to Korean status text ──
//
// The status string is what shows in the character's overlay, so it doubles as a
// human label even before agentName plumbing lands.

export function formatToolStatus(toolName: string, _input?: unknown): string {
  switch (toolName) {
    case 'analyze':
      return '법령·규정 근거 검토';
    case 'draft':
      return '질문별 답변 작성';
    case 'compose':
      return '어조·안내 설계';
    case 'synthesize':
      return '최종 초안 종합';
    default:
      return `Using ${toolName}`;
  }
}

// ── normalizeHookEvent: the single normalization boundary ──
//
// Mirrors the Claude normalizer for the subset of events a self-emitting agent
// program needs. No subagent/team events (single-agent-per-session model).

function normalizeHookEvent(
  raw: Record<string, unknown>,
): { sessionId: string; event: AgentEvent } | null {
  const eventName = raw.hook_event_name;
  const sessionId = raw.session_id;
  if (typeof eventName !== 'string' || typeof sessionId !== 'string') return null;

  switch (eventName) {
    case 'PreToolUse': {
      const toolName = typeof raw.tool_name === 'string' ? raw.tool_name : '';
      const toolInput =
        typeof raw.tool_input === 'object' && raw.tool_input !== null
          ? (raw.tool_input as Record<string, unknown>)
          : {};
      return {
        sessionId,
        event: {
          kind: 'toolStart',
          toolId: `hook-${Date.now()}`,
          toolName,
          input: toolInput,
        },
      };
    }

    case 'PostToolUse':
    case 'PostToolUseFailure':
      return { sessionId, event: { kind: 'toolEnd', toolId: 'current' } };

    case 'Stop':
      return { sessionId, event: { kind: 'turnEnd' } };

    case 'Notification': {
      const notificationType =
        typeof raw.notification_type === 'string' ? raw.notification_type : '';
      if (notificationType === 'idle_prompt') {
        return { sessionId, event: { kind: 'turnEnd', awaitingInput: true } };
      }
      return null;
    }

    case 'SessionStart':
      return {
        sessionId,
        event: {
          kind: 'sessionStart',
          source: typeof raw.source === 'string' ? raw.source : undefined,
          cwd: typeof raw.cwd === 'string' ? raw.cwd : undefined,
          agentName: typeof raw.agent_name === 'string' ? raw.agent_name : undefined,
        },
      };

    case 'SessionEnd':
      return {
        sessionId,
        event: {
          kind: 'sessionEnd',
          reason: typeof raw.reason === 'string' ? raw.reason : undefined,
        },
      };

    default:
      return null;
  }
}

// ── Hook lifecycle: no-ops ──
//
// The agent program POSTs hooks itself; there is no external settings file to
// install into. `hooksEnabled` gates the heuristic scanners only, not hook
// reception, so reporting "installed" keeps the toggle a no-op.

function installHooks(_serverUrl: string, _authToken: string): Promise<void> {
  return Promise.resolve();
}

function uninstallHooks(): Promise<void> {
  return Promise.resolve();
}

function areHooksInstalled(): Promise<boolean> {
  return Promise.resolve(true);
}

// ── The provider ──

export const openrouterProvider: HookProvider = {
  kind: 'hook',
  id: 'openrouter',
  displayName: 'OpenRouter Agents',
  protocolVersion: 1,

  normalizeHookEvent,

  installHooks,
  uninstallHooks,
  areHooksInstalled,

  formatToolStatus,
  permissionExemptTools: new Set(),
  subagentToolNames: new Set(),
  // Only `analyze` reads; everything else (draft/compose/synthesize) types.
  readingTools: new Set(['analyze']),
};
