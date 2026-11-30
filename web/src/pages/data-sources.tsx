import { usePermission } from '@/api/identity-hooks';
import { PermissionNotice } from '@/components/ui/permission-notice';
import { useId, useMemo, useState, type ReactNode } from 'react';
import { useMeta } from '@/api/hooks';
import {
  useImportedDatasets,
  useImportSchema,
  usePreviewImport,
  usePublishImport,
  useValidateImport,
} from '@/api/import-hooks';
import type {
  ImportFilePreview,
  ImportSchema,
  ImportTable,
  ImportValidation,
} from '@/api/types';
import { ValidationResults } from '@/components/data-sources/validation-results';
import { PageHeader } from '@/components/layout/page-header';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { CapabilityNotice } from '@/components/ui/capability-notice';
import { Input } from '@/components/ui/input';
import { QueryState } from '@/components/ui/query-state';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { formatNumber } from '@/lib/format';
import {
  assignFile,
  buildPlan,
  draftFromPreview,
  draftProblems,
  humanize,
  isDateColumn,
  isNumericColumn,
  updateTable,
  type ColumnChoice,
  type ImportDraft,
} from '@/lib/import-plan';

const selectStyle = 'h-9 min-w-0 w-full rounded-md border bg-card px-2 text-sm';
const NOT_MAPPED = '__none__';
const CONSTANT = '__constant__';

function Step({
  number,
  title,
  description,
  children,
}: {
  number: number;
  title: string;
  description: string;
  children: ReactNode;
}) {
  const heading = useId();
  return (
    <Card
      appearance="section"
      aria-labelledby={heading}
      role="region"
      className="space-y-4"
    >
      <div>
        <h2 id={heading} className="text-lg font-semibold tracking-tight">
          <span className="mr-2 text-subtle">{number}.</span>
          {title}
        </h2>
        <p className="mt-1 text-sm text-subtle">{description}</p>
      </div>
      {children}
    </Card>
  );
}

/** A labelled control; the id links the visible label to the input for assistive tech. */
function Field({
  label,
  children,
}: {
  label: string;
  children: (id: string) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="grid gap-2 text-sm font-medium">
      <label htmlFor={id}>{label}</label>
      {children(id)}
    </div>
  );
}

const errorText = (error: unknown) =>
  error instanceof Error ? error.message : 'The request failed. Try again.';

function CurrentData() {
  const meta = useMeta();
  const imported = useImportedDatasets();
  const dataset = meta.data?.dataset;
  return (
    <Card appearance="section" className="space-y-4">
      <h2 className="text-lg font-semibold tracking-tight">Current data</h2>
      {dataset && (
        <p className="text-sm">
          Planning on <span className="font-semibold">{dataset.preset}</span>,
          as of {dataset.as_of}{' '}
          <Badge variant={dataset.simulated ? 'info' : 'success'}>
            {dataset.simulated ? 'Simulated market' : 'Imported data'}
          </Badge>
        </p>
      )}
      {imported.error || !imported.data ? (
        <QueryState
          label="published imports"
          height={80}
          error={imported.error}
          retry={() => void imported.refetch()}
        />
      ) : imported.data.items.length === 0 ? (
        <p className="text-sm text-subtle">
          No imported datasets on this server yet. Publish one below to plan on
          your own bookings, quotes and supplier offers.
        </p>
      ) : (
        <Table aria-label="Published imports">
          <TableHeader>
            <TableRow>
              <TableHead scope="col">Dataset</TableHead>
              <TableHead scope="col">As of</TableHead>
              <TableHead scope="col" className="text-right">
                Bookings rows
              </TableHead>
              <TableHead scope="col">How to use</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {imported.data.items.map((item) => (
              <TableRow key={item.name}>
                <TableCell className="font-medium">{item.name}</TableCell>
                <TableCell>{item.as_of}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {formatNumber(item.rows.bookings ?? 0)}
                </TableCell>
                <TableCell className="min-w-64 whitespace-normal">
                  {item.activation}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </Card>
  );
}

function choiceValue(choice: ColumnChoice | undefined) {
  if (!choice || 'none' in choice) return NOT_MAPPED;
  return 'constant' in choice ? CONSTANT : choice.source;
}

function TableMapping({
  table,
  draft,
  sources,
  onChange,
}: {
  table: ImportTable;
  draft: ImportDraft;
  sources: readonly string[];
  onChange: (draft: ImportDraft) => void;
}) {
  const tableDraft = draft.tables[table.name];
  if (!tableDraft) return null;
  const setChoice = (column: string, choice: ColumnChoice) =>
    onChange(
      updateTable(draft, table.name, (current) => ({
        ...current,
        columns: { ...current.columns, [column]: choice },
      })),
    );
  const setExtra = (
    key: 'dateFormats' | 'scales',
    column: string,
    value: string,
  ) =>
    onChange(
      updateTable(draft, table.name, (current) => ({
        ...current,
        [key]: { ...current[key], [column]: value },
      })),
    );
  return (
    <div className="space-y-2">
      <h3 className="font-semibold">
        {humanize(table.name)}{' '}
        {table.required && <Badge variant="outline">Required table</Badge>}
      </h3>
      {table.keys.length > 0 && (
        <p className="text-xs text-subtle">
          Each combination of {table.keys.join(', ')} must appear once.
        </p>
      )}
      <Table aria-label={`${humanize(table.name)} column mapping`}>
        <TableHeader>
          <TableRow>
            <TableHead scope="col">Column</TableHead>
            <TableHead scope="col">Expected</TableHead>
            <TableHead scope="col">Take it from</TableHead>
            <TableHead scope="col">Constant, format or scale</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {table.columns.map((column) => {
            const choice = tableDraft.columns[column.name];
            const value = choiceValue(choice);
            const label = `${humanize(table.name)} ${column.name}`;
            return (
              <TableRow key={column.name}>
                <TableCell className="font-mono text-xs">
                  {column.name}
                  {column.required && (
                    <span
                      className="ml-1 text-destructive"
                      aria-label="required"
                    >
                      *
                    </span>
                  )}
                </TableCell>
                <TableCell className="min-w-44 text-xs whitespace-normal text-subtle">
                  {[column.type, column.unit, ...column.rules]
                    .filter(Boolean)
                    .join(' · ')}
                </TableCell>
                <TableCell className="min-w-44">
                  <select
                    aria-label={`Source for ${label}`}
                    className={selectStyle}
                    value={value}
                    onChange={(event) => {
                      const next = event.target.value;
                      setChoice(
                        column.name,
                        next === NOT_MAPPED
                          ? { none: true }
                          : next === CONSTANT
                            ? { constant: '' }
                            : { source: next },
                      );
                    }}
                  >
                    <option value={NOT_MAPPED}>Not mapped</option>
                    {sources.map((source) => (
                      <option key={source} value={source}>
                        {source}
                      </option>
                    ))}
                    <option value={CONSTANT}>Same value for every row…</option>
                  </select>
                </TableCell>
                <TableCell className="min-w-44">
                  {choice && 'constant' in choice ? (
                    <Input
                      aria-label={`Constant for ${label}`}
                      value={choice.constant}
                      onChange={(event) =>
                        setChoice(column.name, { constant: event.target.value })
                      }
                    />
                  ) : isDateColumn(column) && value !== NOT_MAPPED ? (
                    <Input
                      aria-label={`Date format for ${label}`}
                      placeholder="ISO (YYYY-MM-DD)"
                      value={tableDraft.dateFormats[column.name] ?? ''}
                      onChange={(event) =>
                        setExtra('dateFormats', column.name, event.target.value)
                      }
                    />
                  ) : isNumericColumn(column) && value !== NOT_MAPPED ? (
                    <Input
                      aria-label={`Scale for ${label}`}
                      inputMode="decimal"
                      placeholder="1 (e.g. 0.01 for paise)"
                      value={tableDraft.scales[column.name] ?? ''}
                      onChange={(event) =>
                        setExtra('scales', column.name, event.target.value)
                      }
                    />
                  ) : (
                    <span className="text-xs text-subtle">—</span>
                  )}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}

function Wizard({ schema }: { schema: ImportSchema }) {
  const preview = usePreviewImport();
  const validate = useValidateImport();
  const publish = usePublishImport();
  const canPublish = usePermission('data:publish');
  const [files, setFiles] = useState<File[]>([]);
  const [previews, setPreviews] = useState<ImportFilePreview[]>([]);
  const [draft, setDraft] = useState<ImportDraft | null>(null);
  const [checked, setChecked] = useState<{
    plan: string;
    result: ImportValidation;
  } | null>(null);
  const [name, setName] = useState('');
  const totalBytes = files.reduce((sum, file) => sum + file.size, 0);
  const tooLarge = totalBytes > schema.max_total_bytes;
  const tooMany = files.length > schema.max_files;
  const problems = draft ? draftProblems(draft, schema) : [];
  const plan = useMemo(() => (draft ? buildPlan(draft) : null), [draft]);
  const planKey = plan ? JSON.stringify(plan) : '';
  const fresh = checked?.plan === planKey;
  const usedFiles = useMemo(() => {
    const names = new Set(
      plan ? Object.values(plan.tables).flatMap((table) => table.files) : [],
    );
    return files.filter((file) => names.has(file.name));
  }, [files, plan]);

  const choose = (list: FileList | null) => {
    setFiles(list ? [...list] : []);
    setPreviews([]);
    setDraft(null);
    setChecked(null);
    preview.reset();
    validate.reset();
    publish.reset();
  };
  const readFiles = () =>
    preview.mutate(files, {
      onSuccess: (result) => {
        setPreviews(result.files);
        setDraft(draftFromPreview(schema, result.files));
      },
    });
  const runCheck = () => {
    if (!plan) return;
    validate.mutate(
      { plan, files: usedFiles },
      { onSuccess: (result) => setChecked({ plan: planKey, result }) },
    );
  };
  const assigned = (table: string) =>
    previews.filter((item) => draft?.assignments[item.file] === table);

  const stage = checked ? 5 : draft ? 2 : 1;
  return (
    <>
      <ol
        aria-label="Import steps"
        className="grid grid-cols-5 border-y text-xs sm:text-sm"
      >
        {['Upload', 'Dates', 'Map', 'Check', 'Publish'].map((label, index) => {
          const step = index + 1;
          return (
            <li
              key={label}
              aria-current={step === stage ? 'step' : undefined}
              className={
                'min-w-0 border-r px-2 py-3 last:border-r-0 sm:px-4 ' +
                (step === stage
                  ? 'font-semibold text-foreground'
                  : step < stage
                    ? 'text-foreground'
                    : 'text-subtle')
              }
            >
              <span
                className={
                  'mr-1.5 tabular-nums ' +
                  (step <= stage ? 'text-accent-text' : '')
                }
              >
                {step}
              </span>
              {label}
            </li>
          );
        })}
      </ol>
      <Step
        number={1}
        title="Upload files"
        description={`CSV or Parquet, up to ${schema.max_files} files and ${formatNumber(schema.max_total_bytes / 1_000_000)} MB in total. Files are checked in a private temporary folder and discarded unless you publish.`}
      >
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Choose files">
            {(id) => (
              <Input
                id={id}
                type="file"
                multiple
                accept={schema.accepted_extensions.join(',')}
                onChange={(event) => choose(event.target.files)}
              />
            )}
          </Field>
          <Button
            onClick={readFiles}
            disabled={!files.length || tooLarge || tooMany || preview.isPending}
          >
            {preview.isPending ? 'Reading…' : 'Read files'}
          </Button>
        </div>
        {files.length > 0 && (
          <p className="text-sm text-subtle">
            {formatNumber(files.length)} files ·{' '}
            {formatNumber(totalBytes / 1_000_000, 1)} MB
          </p>
        )}
        {(tooLarge || tooMany) && (
          <p role="alert" className="text-sm text-destructive">
            {tooMany
              ? `Choose at most ${schema.max_files} files.`
              : `Files total more than ${formatNumber(schema.max_total_bytes / 1_000_000)} MB.`}
          </p>
        )}
        {preview.error && (
          <p role="alert" className="text-sm text-destructive">
            {errorText(preview.error)}
          </p>
        )}
        {draft && previews.length > 0 && (
          <Table aria-label="Uploaded files">
            <TableHeader>
              <TableRow>
                <TableHead scope="col">File</TableHead>
                <TableHead scope="col" className="text-right">
                  Rows
                </TableHead>
                <TableHead scope="col">Columns found</TableHead>
                <TableHead scope="col">Import as</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {previews.map((item) => (
                <TableRow key={item.file}>
                  <TableCell
                    className="max-w-48 truncate font-medium"
                    title={item.file}
                  >
                    {item.file}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {formatNumber(item.rows)}
                  </TableCell>
                  <TableCell className="min-w-56 text-xs whitespace-normal text-subtle">
                    {item.columns.map((column) => column.name).join(', ')}
                  </TableCell>
                  <TableCell className="min-w-44">
                    <select
                      aria-label={`Table for ${item.file}`}
                      className={selectStyle}
                      value={draft.assignments[item.file] ?? ''}
                      onChange={(event) =>
                        setDraft(
                          assignFile(
                            draft,
                            schema,
                            previews,
                            item.file,
                            event.target.value,
                          ),
                        )
                      }
                    >
                      <option value="">Do not import</option>
                      {schema.tables.map((table) => (
                        <option key={table.name} value={table.name}>
                          {humanize(table.name)}
                          {table.required ? ' (required)' : ''}
                        </option>
                      ))}
                    </select>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Step>

      {draft && (
        <>
          <Step
            number={2}
            title="Dataset dates"
            description="The as-of date is the decision date: nothing observed after it may be imported. Planning covers stays up to the horizon end."
          >
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {(
                [
                  ['history_start', 'History starts'],
                  ['as_of', 'As-of date'],
                  ['horizon_end', 'Horizon ends'],
                ] as const
              ).map(([key, label]) => (
                <Field key={key} label={label}>
                  {(id) => (
                    <Input
                      id={id}
                      type="date"
                      value={draft[key]}
                      onChange={(event) =>
                        setDraft({ ...draft, [key]: event.target.value })
                      }
                    />
                  )}
                </Field>
              ))}
              <Field label="Longest booking lead (weeks)">
                {(id) => (
                  <Input
                    id={id}
                    inputMode="numeric"
                    value={draft.max_lead_weeks}
                    onChange={(event) =>
                      setDraft({ ...draft, max_lead_weeks: event.target.value })
                    }
                  />
                )}
              </Field>
            </div>
            <ul className="list-disc space-y-1 pl-5 text-xs text-subtle">
              {schema.clock_rules.map((rule) => (
                <li key={rule}>{rule}</li>
              ))}
            </ul>
          </Step>

          <Step
            number={3}
            title="Map columns"
            description="Matching names are mapped automatically. Required columns (*) need a source column or a constant; unmapped extra columns are ignored."
          >
            {schema.tables.filter((table) => draft.tables[table.name])
              .length === 0 ? (
              <p className="text-sm text-subtle">
                Assign at least one file to a table.
              </p>
            ) : (
              schema.tables
                .filter((table) => draft.tables[table.name])
                .map((table) => (
                  <TableMapping
                    key={table.name}
                    table={table}
                    draft={draft}
                    sources={[
                      ...new Set(
                        assigned(table.name).flatMap((item) =>
                          item.columns.map((column) => column.name),
                        ),
                      ),
                    ]}
                    onChange={setDraft}
                  />
                ))
            )}
          </Step>

          <Step
            number={4}
            title="Check (dry run)"
            description="Validates every row against the data contract: types, units, keys, duplicates, references and dates. Nothing is stored."
          >
            {problems.length > 0 && (
              <ul
                aria-label="Before checking"
                className="list-disc space-y-1 pl-5 text-sm text-warning"
              >
                {problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            )}
            <Button
              onClick={runCheck}
              disabled={problems.length > 0 || validate.isPending}
            >
              {validate.isPending ? 'Checking…' : 'Check files'}
            </Button>
            {validate.error && (
              <p role="alert" className="text-sm text-destructive">
                {errorText(validate.error)}
              </p>
            )}
            {checked && !fresh && (
              <p className="text-sm text-warning">
                The mapping changed after this check. Check again before
                publishing.
              </p>
            )}
            {checked && <ValidationResults result={checked.result} />}
          </Step>

          <Step
            number={5}
            title="Publish"
            description="Stores the validated dataset under a name. Publishing never replaces existing content: changed files need a new name."
          >
            <CapabilityNotice
              capability={schema.publish}
              feature="Publishing imports"
            />
            <PermissionNotice reason={canPublish.reason} />
            <div className="flex flex-wrap items-end gap-3">
              <Field label="Dataset name">
                {(id) => (
                  <Input
                    id={id}
                    value={name}
                    placeholder="agency-q4-2026"
                    onChange={(event) =>
                      setName(event.target.value.toLowerCase())
                    }
                  />
                )}
              </Field>
              <Button
                onClick={() =>
                  canPublish.allowed &&
                  plan &&
                  publish.mutate({ plan, name, files: usedFiles })
                }
                disabled={
                  !canPublish.allowed ||
                  !schema.publish.available ||
                  !fresh ||
                  !checked?.result.valid ||
                  !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(name) ||
                  publish.isPending
                }
              >
                {publish.isPending ? 'Publishing…' : 'Publish dataset'}
              </Button>
            </div>
            {!fresh || !checked?.result.valid ? (
              <p className="text-xs text-subtle">
                Publishing unlocks after a successful check of the current
                mapping.
              </p>
            ) : null}
            {publish.error && (
              <p role="alert" className="text-sm text-destructive">
                {errorText(publish.error)}
              </p>
            )}
            {publish.data && (
              <p
                role="status"
                className="rounded-md border border-success/40 bg-success-tint p-3 text-sm"
              >
                Published{' '}
                <span className="font-semibold">{publish.data.name}</span> (
                {formatNumber(publish.data.rows.bookings ?? 0)} bookings rows).{' '}
                {publish.data.activation}
              </p>
            )}
          </Step>
        </>
      )}
    </>
  );
}

export default function DataSources() {
  const schema = useImportSchema();
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Admin"
        title="Data sources"
        description="Bring your own bookings, rate quotes and supplier offers: upload files, map columns, check every row, then publish a dataset to plan on."
      />
      <CurrentData />
      {schema.error || !schema.data ? (
        <QueryState
          label="import template"
          error={schema.error}
          retry={() => void schema.refetch()}
        />
      ) : (
        <Wizard schema={schema.data} />
      )}
    </div>
  );
}
