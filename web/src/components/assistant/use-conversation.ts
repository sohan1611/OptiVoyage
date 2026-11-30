import { demoResetEvent } from '@/lib/storage';
import { useEffect, useRef, useState } from 'react';
import { useAssistantChat } from '@/api/assistant-hooks';
import { ApiError } from '@/api/client';
import type { AssistantContext } from '@/api/types';
import {
  messageLimit,
  readConversation,
  saveConversation,
  type ConversationMessage,
} from './conversation';

type RateLimit = {
  error: ApiError;
  at?: number;
  estimated: boolean;
  waiting: boolean;
};

function rateLimit(error: ApiError): RateLimit {
  const now = Date.now();
  const seconds = Number(error.retryAfter);
  if (Number.isSafeInteger(seconds) && seconds > 0 && seconds <= 86_400)
    return { error, at: now + seconds * 1000, estimated: false, waiting: true };

  // Cross-origin responses may hide the header. The published limits reset on UTC boundaries.
  const detail = error.detail ?? '';
  const window = /\bper minute\b/i.test(detail)
    ? 60_000
    : /\bper day\b/i.test(detail)
      ? 86_400_000
      : undefined;
  return window
    ? {
        error,
        at: (Math.floor(now / window) + 1) * window,
        estimated: true,
        waiting: true,
      }
    : { error, estimated: false, waiting: false };
}

export function useConversation(context: AssistantContext, available: boolean) {
  const [thread, setThread] = useState(readConversation);
  const [limit, setLimit] = useState<RateLimit>();
  const active = useRef<AbortController | null>(null);
  const chat = useAssistantChat();
  useEffect(() => saveConversation(thread), [thread]);
  useEffect(() => () => active.current?.abort(), []);
  const resetMutation = chat.reset;
  useEffect(() => {
    const clear = () => {
      active.current?.abort();
      active.current = null;
      resetMutation();
      setThread({ shareContext: true, messages: [] });
    };
    window.addEventListener(demoResetEvent, clear);
    return () => window.removeEventListener(demoResetEvent, clear);
  }, [resetMutation]);
  useEffect(() => {
    if (!limit?.waiting || limit.at === undefined) return;
    const timer = setTimeout(
      () => {
        setLimit((current) =>
          current === limit ? { ...limit, waiting: false } : current,
        );
      },
      Math.max(0, limit.at - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [limit]);

  const ready = available && !limit?.waiting;
  const run = (messages: ConversationMessage[]) => {
    const controller = new AbortController();
    active.current = controller;
    setLimit(undefined);
    chat.mutate(
      {
        signal: controller.signal,
        request: {
          messages: messages.slice(-10).map(({ role, content }) => ({
            role,
            content: Array.from(content).slice(0, messageLimit).join(''),
          })),
          ...(thread.shareContext ? { context } : {}),
        },
      },
      {
        onSuccess: (reply) => {
          if (active.current !== controller) return;
          setThread((previous) => ({
            ...previous,
            messages: [
              ...previous.messages,
              {
                role: 'assistant',
                content: reply.reply,
                tools_used: reply.tools_used,
                references: reply.references,
              },
            ],
          }));
        },
        onError: (error) => {
          if (
            active.current === controller &&
            error instanceof ApiError &&
            error.status === 429
          )
            setLimit(rateLimit(error));
        },
        onSettled: () => {
          if (active.current === controller) active.current = null;
        },
      },
    );
  };

  const send = (question: string) => {
    const content = question.trim();
    if (!ready || active.current || !content || content.length > messageLimit)
      return false;
    const messages: ConversationMessage[] = [
      ...thread.messages,
      { role: 'user', content },
    ];
    setThread((previous) => ({ ...previous, messages }));
    run(messages);
    return true;
  };

  const retry = () => {
    if (!ready || thread.messages.at(-1)?.role !== 'user') return;
    active.current?.abort();
    run(thread.messages);
  };

  const reset = () => {
    active.current?.abort();
    active.current = null;
    chat.reset();
    setThread((previous) => ({ ...previous, messages: [] }));
    if (!limit?.waiting) setLimit(undefined);
  };

  return {
    ...thread,
    setSharing: (shareContext: boolean) =>
      setThread((previous) => ({ ...previous, shareContext })),
    ready,
    send,
    retry,
    reset,
    limit,
    pending: chat.isPending,
    error: chat.error,
  };
}
