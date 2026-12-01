import { hasPrivateIdentity, useIdentity } from '@/api/identity';
import { z } from 'zod';
import { assistantStorageKey } from '@/lib/storage';

export const messageLimit = 2_000;
const text = { content: z.string() };
const threadSchema = z.object({
  shareContext: z.boolean(),
  messages: z.array(
    z.discriminatedUnion('role', [
      z.object({ role: z.literal('user'), ...text }),
      z.object({
        role: z.literal('assistant'),
        ...text,
        tools_used: z.array(
          z.object({ name: z.string(), summary: z.string() }),
        ),
        references: z.array(
          z.object({
            kind: z.enum([
              'plan',
              'product',
              'session',
              'backtest',
              'opportunities',
              'page',
            ]),
            id: z.string(),
            label: z.string(),
            path: z.string(),
          }),
        ),
      }),
    ]),
  ),
});

export type Conversation = z.infer<typeof threadSchema>;
export type ConversationMessage = Conversation['messages'][number];

export function readConversation(): Conversation {
  if (hasPrivateIdentity(useIdentity.getState()))
    return { shareContext: true, messages: [] };
  try {
    const saved: unknown = JSON.parse(
      sessionStorage.getItem(assistantStorageKey) ?? 'null',
    );
    const result = threadSchema.safeParse(saved);
    if (result.success) return result.data;
  } catch {
    // Chat can run for this visit when session storage is unavailable.
  }
  return { shareContext: true, messages: [] };
}

export function saveConversation(conversation: Conversation) {
  if (hasPrivateIdentity(useIdentity.getState())) return;
  try {
    if (conversation.shareContext && !conversation.messages.length)
      sessionStorage.removeItem(assistantStorageKey);
    else
      sessionStorage.setItem(assistantStorageKey, JSON.stringify(conversation));
  } catch {
    // Keep this visit's conversation in memory if session storage is blocked.
  }
}
