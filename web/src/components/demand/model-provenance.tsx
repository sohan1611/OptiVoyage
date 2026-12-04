import type { ModelInfo } from '@/api/types';
import { deadlineDate } from '@/lib/order-deadline';
import { GlossaryDefinition } from '@/components/ui/glossary';

export function ModelProvenance({
  model,
  asOf,
}: {
  model: ModelInfo;
  asOf?: string;
}) {
  return (
    <div className="space-y-2">
      {asOf && model.training_data_end && model.training_data_end > asOf && (
        <p
          role="alert"
          className="rounded-md border border-destructive/30 bg-rose-tint p-2 text-sm font-medium text-destructive"
        >
          Model data extends past the decision date
        </p>
      )}
      <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[max-content_minmax(0,1fr)]">
        <dt className="text-subtle">Training data through</dt>
        <dd>
          {model.training_data_end ? (
            <time dateTime={model.training_data_end}>
              {deadlineDate(model.training_data_end)}
            </time>
          ) : (
            'Unavailable'
          )}
        </dd>
        <dt className="text-subtle">Forecast from week of</dt>
        <dd>
          <time dateTime={model.forecast_origin}>
            {deadlineDate(model.forecast_origin)}
          </time>
        </dd>
        <dt className="text-subtle">Model</dt>
        <dd className="wrap-anywhere">
          <span>{model.name}</span> ·{' '}
          <span title={model.version}>{model.version.slice(0, 12)}</span>
        </dd>
        <dt className="text-xs text-subtle">
          Artifact built <GlossaryDefinition label="Artifact built" />
        </dt>
        <dd className="text-xs text-subtle">
          <time dateTime={model.trained_at}>
            {deadlineDate(model.trained_at)}
          </time>
        </dd>
      </dl>
      <details className="text-xs text-subtle">
        <summary className="cursor-pointer" title={model.dataset_revision}>
          Dataset revision
        </summary>
        <p className="mt-1 wrap-anywhere">{model.dataset_revision}</p>
      </details>
    </div>
  );
}
