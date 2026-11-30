import { Amount } from '@/components/ui/amount';
import { useState } from 'react';
import { format, parseISO } from 'date-fns';
import type { ExcludedOffer, PlanResponse } from '@/api/types';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { constraintNames, formatConstraint } from './constraint-format';
import { ExcludeOfferButton, type OfferEdits } from './offer-controls';

const reasonNames: Record<ExcludedOffer['reason'], string> = {
  negative_margin: 'Negative expected margin',
  risk_penalty: 'Downside risk penalty',
  budget_exhausted: 'Insufficient remaining budget',
  destination_cap: 'Destination cap',
  supplier_cap: 'Supplier cap',
  no_availability: 'Insufficient availability',
  excluded_by_request: 'Excluded by your settings',
  other: 'Other allocation trade-off',
};
const money = { compact: false, decimals: 2 } as const;

export function PlanDiagnostics({
  plan,
  edits,
}: {
  plan: PlanResponse;
  edits: OfferEdits;
}) {
  const [reason, setReason] = useState('');
  const constraints = plan.constraints ?? [];
  const excluded = plan.excluded ?? [];
  const visible = excluded.filter(
    (offer) => !reason || offer.reason === reason,
  );
  const hasDiagnostics = constraints.length > 0 || excluded.length > 0;
  return (
    <Card appearance="section" id="plan-diagnostics">
      <CardHeader>
        <CardTitle>Why this plan</CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        {!hasDiagnostics ? (
          <p className="text-sm text-subtle">
            Diagnostics not available for this saved plan
          </p>
        ) : (
          <>
            {constraints.length > 0 && (
              <Table aria-label="Plan constraints">
                <TableHeader>
                  <TableRow>
                    {['Constraint', 'Limit', 'Used', 'Slack', 'Detail'].map(
                      (label) => (
                        <TableHead scope="col" key={label}>
                          {label}
                        </TableHead>
                      ),
                    )}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {constraints.map(
                    ({ name, limit, used, slack, binding, detail }) => (
                      <TableRow
                        key={name}
                        className={binding ? 'bg-warning/10' : undefined}
                      >
                        <TableHead scope="row" className="min-w-36">
                          <span className="block text-foreground">
                            {constraintNames[name]}
                          </span>
                          {binding && (
                            <Badge variant="warning" className="mt-1">
                              Binding
                            </Badge>
                          )}
                        </TableHead>
                        {[limit, used, slack].map((value, index) => (
                          <TableCell key={index} className="whitespace-nowrap">
                            {formatConstraint(name, value)}
                          </TableCell>
                        ))}
                        <TableCell className="min-w-48">{detail}</TableCell>
                      </TableRow>
                    ),
                  )}
                </TableBody>
              </Table>
            )}
            <div className="space-y-3">
              <h3 className="font-semibold">Not selected</h3>
              {excluded.length === 0 ? (
                <p className="text-sm text-subtle">
                  No excluded offers were reported.
                </p>
              ) : (
                <>
                  <label className="grid w-fit max-w-full gap-1 text-sm font-medium">
                    Exclusion reason
                    <select
                      className="h-10 min-w-0 rounded-md border bg-card px-3 focus-visible:outline-2 focus-visible:outline-ring"
                      value={reason}
                      onChange={(event) => setReason(event.target.value)}
                    >
                      <option value="">All reasons</option>
                      {Object.entries(reasonNames).map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </label>
                  {visible.length === 0 ? (
                    <p role="status" className="text-sm text-subtle">
                      No offers match this reason.
                    </p>
                  ) : (
                    <Table aria-label="Not selected">
                      <TableHeader>
                        <TableRow>
                          {[
                            'Offer',
                            'Reason',
                            'Unit cost',
                            'Expected unit margin',
                            'Action',
                          ].map((label) => (
                            <TableHead scope="col" key={label}>
                              {label}
                            </TableHead>
                          ))}
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {visible.map((offer) => (
                          <TableRow key={offer.offer_id}>
                            <TableHead scope="row" className="min-w-44">
                              <span className="block text-foreground">
                                {offer.product_name}
                              </span>
                              {offer.destination_name} · {offer.supplier_name}
                              <span className="block">
                                {format(
                                  parseISO(offer.travel_week),
                                  'dd MMM yyyy',
                                )}
                              </span>
                            </TableHead>
                            <TableCell className="min-w-48">
                              <strong>{reasonNames[offer.reason]}</strong>
                              <p>{offer.detail}</p>
                            </TableCell>
                            <TableCell className="whitespace-nowrap">
                              {
                                <Amount
                                  value={offer.unit_cost}
                                  options={money}
                                />
                              }
                            </TableCell>
                            <TableCell className="whitespace-nowrap">
                              {
                                <Amount
                                  value={offer.expected_unit_margin}
                                  options={money}
                                />
                              }
                            </TableCell>
                            <TableCell>
                              <ExcludeOfferButton
                                offerId={offer.offer_id}
                                edits={edits}
                              />
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  )}
                </>
              )}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
