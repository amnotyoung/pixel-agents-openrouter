import { describe, expect, it } from 'vitest';

import { openrouterProvider } from '../src/providers/hook/openrouter/openrouter.js';

describe('openrouterProvider', () => {
  it('identifies as a hooks-only provider at protocol v1', () => {
    expect(openrouterProvider.kind).toBe('hook');
    expect(openrouterProvider.id).toBe('openrouter');
    expect(openrouterProvider.protocolVersion).toBe(1);
    // No transcript fallback / team support (single-agent-per-session model).
    expect(openrouterProvider.getSessionDirs).toBeUndefined();
    expect(openrouterProvider.team).toBeUndefined();
  });

  it('reports hooks installed (program POSTs directly; nothing to install)', async () => {
    await expect(openrouterProvider.areHooksInstalled()).resolves.toBe(true);
    await expect(openrouterProvider.installHooks('http://x', 't')).resolves.toBeUndefined();
    await expect(openrouterProvider.uninstallHooks()).resolves.toBeUndefined();
  });

  it('classifies analyze as reading and the rest as typing', () => {
    expect(openrouterProvider.readingTools.has('analyze')).toBe(true);
    expect(openrouterProvider.readingTools.has('draft')).toBe(false);
    expect(openrouterProvider.readingTools.has('synthesize')).toBe(false);
  });

  it('formats known tool names as Korean status text', () => {
    expect(openrouterProvider.formatToolStatus('analyze')).toBe('법령·규정 근거 검토');
    expect(openrouterProvider.formatToolStatus('draft')).toBe('질문별 답변 작성');
    expect(openrouterProvider.formatToolStatus('compose')).toBe('어조·안내 설계');
    expect(openrouterProvider.formatToolStatus('synthesize')).toBe('최종 초안 종합');
    expect(openrouterProvider.formatToolStatus('whatever')).toBe('Using whatever');
  });

  describe('normalizeHookEvent', () => {
    it('drops events without a string session_id / hook_event_name', () => {
      expect(openrouterProvider.normalizeHookEvent({})).toBeNull();
      expect(openrouterProvider.normalizeHookEvent({ hook_event_name: 'Stop' })).toBeNull();
    });

    it('carries agent_name onto sessionStart for the character label', () => {
      const norm = openrouterProvider.normalizeHookEvent({
        hook_event_name: 'SessionStart',
        session_id: 'minwon-A',
        agent_name: '근거분석가',
        cwd: '/w',
      });
      expect(norm).toEqual({
        sessionId: 'minwon-A',
        event: { kind: 'sessionStart', source: undefined, cwd: '/w', agentName: '근거분석가' },
      });
    });

    it('maps PreToolUse to toolStart with tool name + input', () => {
      const norm = openrouterProvider.normalizeHookEvent({
        hook_event_name: 'PreToolUse',
        session_id: 's',
        tool_name: 'analyze',
        tool_input: { topic: 'x' },
      });
      expect(norm?.event).toMatchObject({
        kind: 'toolStart',
        toolName: 'analyze',
        input: { topic: 'x' },
      });
    });

    it('maps PostToolUse to toolEnd and Stop to turnEnd', () => {
      expect(
        openrouterProvider.normalizeHookEvent({ hook_event_name: 'PostToolUse', session_id: 's' })
          ?.event,
      ).toEqual({ kind: 'toolEnd', toolId: 'current' });
      expect(
        openrouterProvider.normalizeHookEvent({ hook_event_name: 'Stop', session_id: 's' })?.event,
      ).toEqual({ kind: 'turnEnd' });
    });

    it('maps idle_prompt Notification to turnEnd(awaitingInput)', () => {
      expect(
        openrouterProvider.normalizeHookEvent({
          hook_event_name: 'Notification',
          session_id: 's',
          notification_type: 'idle_prompt',
        })?.event,
      ).toEqual({ kind: 'turnEnd', awaitingInput: true });
    });

    it('maps SessionEnd to sessionEnd with reason', () => {
      expect(
        openrouterProvider.normalizeHookEvent({
          hook_event_name: 'SessionEnd',
          session_id: 's',
          reason: 'exit',
        })?.event,
      ).toEqual({ kind: 'sessionEnd', reason: 'exit' });
    });
  });
});
