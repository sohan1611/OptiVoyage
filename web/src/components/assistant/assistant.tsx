import { useContext, useEffect, useRef, useState } from 'react';
import { useLocation } from '@tanstack/react-router';
import { MessageSquareText } from 'lucide-react';
import { format, parseISO } from 'date-fns';
import { ApiError } from '@/api/client';
import { useMeta } from '@/api/hooks';
import type { AssistantContext } from '@/api/types';
import { Button } from '@/components/ui/button';
import { CapabilityNotice } from '@/components/ui/capability-notice';
import { ErrorCard } from '@/components/ui/error-card';
import { LoadingState } from '@/components/ui/loading-state';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet';
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { demoResetEvent } from '@/lib/storage';
import { formatNumber } from '@/lib/format';
import { messageLimit } from './conversation';
import { AssistantInventoryContext } from './inventory-context';
import { ReplyEvidence } from './reply-evidence';
import { ReplyText } from './reply-text';
import { defaultStarterQuestions, starterQuestions } from './starters';
import { useConversation } from './use-conversation';

const desktopQuery = '(min-width: 1024px)';

const unreportedCapability = {
  available: false,
  reason: 'This server does not report Assistant availability.',
  alternative: 'Use the planning and analysis pages directly.',
};
const contextId = (value: unknown) =>
  typeof value === 'string' && value.trim() && value.length <= 256
    ? value
    : null;

export function Assistant({ pageTitle }: { pageTitle: string }) {
  const [open, setOpen] = useState(false);
  const [docked, setDocked] = useState(
    () => window.matchMedia(desktopQuery).matches,
  );
  useEffect(() => {
    const media = window.matchMedia(desktopQuery);
    const update = (event: MediaQueryListEvent) => setDocked(event.matches);
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  const [draft, setDraft] = useState('');
  const input = useRef<HTMLTextAreaElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const metadata = useMeta();
  const capability =
    metadata.data?.capabilities.assistant ??
    (metadata.data ? unreportedCapability : undefined);
  const location = useLocation();
  const page = location.pathname.split('/')[2] || 'command-center';
  const view = useContext(AssistantInventoryContext)?.view;
  const inventory = view?.pathname === location.pathname ? view : undefined;
  const context: AssistantContext = {
    page,
    plan_id: contextId(location.search.plan),
    session_id: page === 'live-ops' ? contextId(location.search.session) : null,
    product_id: contextId(inventory?.product),
    travel_week: inventory?.week ?? null,
  };
  const chat = useConversation(context, capability?.available === true);
  const { messages, pending, limit } = chat;
  const topic = [
    context.plan_id && `plan ${context.plan_id}`,
    pageTitle,
    context.session_id && `session ${context.session_id}`,
    inventory?.label || context.product_id,
    context.travel_week &&
      `week of ${format(parseISO(context.travel_week), 'dd MMM yyyy')}`,
  ]
    .filter(Boolean)
    .join(', ');
  const canSend = chat.ready && !pending;
  const send = (question: string) => {
    if (!chat.send(question)) return;
    setDraft('');
    input.current?.focus();
  };
  const retryReply = () => {
    chat.retry();
    input.current?.focus();
  };

  useEffect(() => {
    const clearDraft = () => setDraft('');
    window.addEventListener(demoResetEvent, clearDraft);
    return () => window.removeEventListener(demoResetEvent, clearDraft);
  }, []);

  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if (
        (event.ctrlKey || event.metaKey) &&
        !event.altKey &&
        !event.shiftKey &&
        !event.isComposing &&
        event.key === '/'
      ) {
        event.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, []);
  useEffect(() => {
    if (
      open &&
      capability?.available &&
      document.activeElement === heading.current
    )
      input.current?.focus();
  }, [open, capability?.available]);
  useEffect(() => {
    if (open && scroll.current)
      scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [open, messages.length, pending]);

  const error =
    chat.error instanceof ApiError &&
    chat.error.status === 503 &&
    !chat.error.detail
      ? new Error('The Assistant is busy or is not configured. Try again.')
      : chat.error;

  return (
    <Sheet open={open} onOpenChange={setOpen} modal={!docked}>
      <Tooltip>
        <TooltipTrigger asChild>
          <SheetTrigger asChild>
            <Button
              ref={trigger}
              variant="outline"
              size="sm"
              aria-keyshortcuts="Control+/ Meta+/"
              className="h-8 gap-1.5 px-2 text-xs"
            >
              <MessageSquareText
                className="max-[379px]:hidden"
                aria-hidden="true"
              />
              Assistant
            </Button>
          </SheetTrigger>
        </TooltipTrigger>
        <TooltipContent>Open Assistant (Ctrl+/ or ⌘+/)</TooltipContent>
      </Tooltip>
      <SheetContent
        closeLabel="Close Assistant"
        withOverlay={!docked}
        data-assistant-dock={docked ? '' : undefined}
        className="w-full overflow-hidden border-y-0 border-r-0 border-l-0 bg-background sm:w-[min(30rem,100vw)] sm:border-l lg:top-16 lg:w-96 lg:bg-sidebar lg:shadow-none"
        onInteractOutside={(event) => {
          if (docked) event.preventDefault();
        }}
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          (input.current && !input.current.disabled
            ? input.current
            : heading.current
          )?.focus();
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          trigger.current?.focus();
        }}
      >
        <div className="shrink-0 space-y-3 border-b bg-linen p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 pr-9">
            <SheetTitle
              ref={heading}
              tabIndex={-1}
              className="font-display text-xl font-semibold"
            >
              Assistant
            </SheetTitle>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                chat.reset();
                setDraft('');
                input.current?.focus();
              }}
            >
              New conversation
            </Button>
          </div>
          <SheetDescription className="sr-only">
            Ask about your inventory decisions and the data behind them.
          </SheetDescription>
          <p className="text-xs font-medium text-accent-text">
            Read-only · Answers about workspace data
          </p>
          <div className="flex flex-wrap items-center gap-x-2 text-xs text-subtle">
            <p className="min-w-0 break-words">
              {chat.shareContext
                ? `Answering about: ${topic}`
                : 'Page context cleared'}
            </p>
            <Button
              variant="ghost"
              size="sm"
              className="h-auto px-2 py-1 text-xs"
              onClick={() => chat.setSharing(!chat.shareContext)}
            >
              {chat.shareContext ? 'Clear context' : 'Restore context'}
            </Button>
          </div>
        </div>

        <div
          ref={scroll}
          className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-4"
        >
          <CapabilityNotice capability={capability} feature="Assistant" />
          {capability?.available && (
            <p className="text-xs text-subtle">Assistant available</p>
          )}
          {!capability &&
            (metadata.error ? (
              <ErrorCard
                error={metadata.error}
                title="Unable to check Assistant availability"
                retry={() => void metadata.refetch()}
              />
            ) : (
              <LoadingState
                label="Assistant availability"
                height={0}
                retry={() => void metadata.refetch()}
              >
                <p className="text-sm text-subtle">
                  Checking Assistant availability…
                </p>
              </LoadingState>
            ))}
          {messages.length === 0 && capability?.available && (
            <section aria-labelledby="assistant-starters" className="space-y-2">
              <h3 id="assistant-starters" className="text-sm font-semibold">
                Suggested questions
              </h3>
              <ul className="space-y-2">
                {(starterQuestions[page] ?? defaultStarterQuestions).map(
                  (question) => (
                    <li key={question}>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={!canSend}
                        className="h-auto max-w-full justify-start py-2 text-left whitespace-normal"
                        onClick={() => send(question)}
                      >
                        {question}
                      </Button>
                    </li>
                  ),
                )}
              </ul>
            </section>
          )}
          <ol
            aria-label="Conversation"
            aria-live="polite"
            aria-relevant="additions"
            className="space-y-3"
          >
            {messages.map((message, index) => (
              <li
                key={index}
                className={
                  message.role === 'user'
                    ? 'ml-5 rounded-lg bg-secondary p-3 text-sm'
                    : 'rounded-lg border bg-card p-3 text-sm'
                }
              >
                <p className="mb-1 text-xs font-semibold text-subtle">
                  {message.role === 'user' ? 'You' : 'Assistant'}
                </p>
                {message.role === 'user' ? (
                  <p className="break-words whitespace-pre-wrap">
                    {message.content}
                  </p>
                ) : (
                  <>
                    <ReplyText text={message.content} />
                    <ReplyEvidence
                      tools_used={message.tools_used}
                      references={message.references}
                    />
                  </>
                )}
              </li>
            ))}
          </ol>
          {pending && (
            <LoadingState label="Assistant reply" height={0} retry={retryReply}>
              <p className="text-sm text-subtle">Assistant is typing…</p>
            </LoadingState>
          )}
          {limit && (
            <div
              role="alert"
              className="space-y-2 rounded-md border border-warning/40 p-3 text-sm"
            >
              <p>{limit.error.detail ?? limit.error.message}</p>
              {limit.at !== undefined ? (
                <p>
                  {limit.estimated ? 'Estimated retry time' : 'Retry at'}{' '}
                  <time dateTime={new Date(limit.at).toISOString()}>
                    {format(limit.at, 'dd MMM yyyy, HH:mm:ss')}
                  </time>{' '}
                  (local time).
                </p>
              ) : (
                <p>The server did not provide a retry time.</p>
              )}
              {messages.at(-1)?.role === 'user' && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!canSend}
                  onClick={retryReply}
                >
                  Retry reply
                </Button>
              )}
            </div>
          )}
          {error &&
            !(error instanceof ApiError && error.status === 429) &&
            !limit &&
            capability?.available && (
              <ErrorCard
                error={error}
                title="Unable to get an Assistant reply"
                retryLabel="Retry reply"
                retry={retryReply}
              />
            )}
        </div>

        <div className="shrink-0 space-y-3 border-t bg-card p-4 lg:bg-sidebar">
          <form
            className="space-y-2"
            onSubmit={(event) => {
              event.preventDefault();
              send(draft);
            }}
          >
            <label
              htmlFor="assistant-message"
              className="block text-sm font-medium"
            >
              Message
            </label>
            <textarea
              ref={input}
              id="assistant-message"
              className="max-h-32 min-h-18 w-full resize-y rounded-md border border-input bg-linen p-2 text-sm focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-60"
              value={draft}
              disabled={capability?.available !== true}
              rows={2}
              maxLength={messageLimit}
              aria-describedby="assistant-message-length"
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (
                  event.key === 'Enter' &&
                  !event.shiftKey &&
                  !event.nativeEvent.isComposing
                ) {
                  event.preventDefault();
                  if (canSend) send(draft);
                }
              }}
            />
            <div className="flex items-center justify-between gap-2">
              <span
                id="assistant-message-length"
                className="text-xs text-subtle"
              >
                {formatNumber(draft.length)} / {formatNumber(messageLimit)}{' '}
                characters
              </span>
              <Button
                type="submit"
                size="sm"
                disabled={!canSend || !draft.trim()}
              >
                Send
              </Button>
            </div>
          </form>
          <p className="text-xs text-subtle">
            Answers are generated by a language model from OptiVoyage&apos;s
            simulated data and can be wrong — check figures on the linked
            screens.
          </p>
        </div>
      </SheetContent>
    </Sheet>
  );
}
