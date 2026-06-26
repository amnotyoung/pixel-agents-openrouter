/**
 * Provider registry: re-exports all bundled providers.
 *
 * Adding a new CLI provider:
 *   1. Create `server/src/providers/hook/<cli>/<cli>.ts` implementing HookProvider.
 *      (File-based and stream-based provider types will land when the first such
 *       provider ships.)
 *   2. Add an export line below + an entry in REGISTRY.
 *
 * The adapter (VS Code extension, standalone CLI, etc.) imports from here rather
 * than reaching into each provider directory directly.
 */

import type { HookProvider } from '../../../core/src/provider.js';
import { claudeProvider } from './hook/claude/claude.js';
import { openrouterProvider } from './hook/openrouter/openrouter.js';

export { claudeProvider } from './hook/claude/claude.js';
export { copyHookScript } from './hook/claude/claudeHookInstaller.js';
export { openrouterProvider } from './hook/openrouter/openrouter.js';

/** All bundled providers keyed by id. */
const REGISTRY: Record<string, HookProvider> = {
  [claudeProvider.id]: claudeProvider,
  [openrouterProvider.id]: openrouterProvider,
};

/** Look up a provider by id, falling back to Claude (the reference provider). */
export function getProvider(id: string | undefined): HookProvider {
  return (id && REGISTRY[id]) || claudeProvider;
}

/**
 * The single active provider for this process, selected by the
 * `PIXEL_AGENTS_PROVIDER` env var (default: 'claude'). The standalone CLI injects
 * one provider into the runtime; the hook HTTP route's `:providerId` param is not
 * used for dispatch (see hookEventHandler `_providerId`).
 */
export function getActiveProvider(): HookProvider {
  return getProvider(process.env.PIXEL_AGENTS_PROVIDER);
}
