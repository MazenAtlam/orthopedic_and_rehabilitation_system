import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { operationsApi } from '../../api/endpoints';
import { Badge, Card, Empty, ErrorNote, buttonClass, inputClass } from '../record/ui';

export const Inventory: React.FC<{ isAdmin: boolean }> = ({ isAdmin }) => {
  const cache = useQueryClient();
  const [selected, select] = React.useState<number | null>(null);
  const items = useQuery({
    queryKey: ['inventory'],
    queryFn: async () => (await operationsApi.inventory()).data,
  });
  const history = useQuery({
    queryKey: ['inventory-history', selected],
    queryFn: async () => (await operationsApi.stockHistory(selected!)).data,
    enabled: selected !== null,
  });
  const create = useMutation({
    mutationFn: (data: { sku: string; name: string; reorder_at: number }) =>
      operationsApi.createStock(data),
    onSuccess: () => cache.invalidateQueries({ queryKey: ['inventory'] }),
  });
  const adjust = useMutation({
    mutationFn: ({ id, change, reason }: { id: number; change: number; reason: string }) =>
      operationsApi.adjustStock(id, { change, reason }),
    onSuccess: (_, inputs) => {
      void cache.invalidateQueries({ queryKey: ['inventory'] });
      return cache.invalidateQueries({ queryKey: ['inventory-history', inputs.id] });
    },
  });
  const active = items.data?.find((row) => row.item_id === selected);
  return (
    <Card title="ERP · Clinic inventory">
      <p className="text-sm text-slate-600">
        Track supplies, flag stock at or below the reorder level, and review adjustments.
      </p>
      <ErrorNote error={items.error || create.error || adjust.error || history.error} />
      {items.isPending && <p role="status">Loading inventory…</p>}
      {isAdmin && (
        <form
          className="grid gap-2 sm:grid-cols-4"
          onSubmit={(event) => {
            event.preventDefault();
            const form = event.currentTarget;
            const data = new FormData(form);
            create.mutate(
              {
                sku: String(data.get('sku')),
                name: String(data.get('name')),
                reorder_at: Number(data.get('reorder')),
              },
              { onSuccess: () => form.reset() },
            );
          }}
        >
          <label>
            SKU
            <input name="sku" className={inputClass} maxLength={36} required />
          </label>
          <label>
            Item name
            <input name="name" className={inputClass} maxLength={100} required />
          </label>
          <label>
            Reorder level
            <input
              name="reorder"
              className={inputClass}
              type="number"
              min={0}
              max={1000000}
              step={1}
              required
            />
          </label>
          <button className={`${buttonClass} self-end`} disabled={create.isPending}>
            Add item
          </button>
        </form>
      )}
      {items.data?.length === 0 && <Empty>No inventory items yet.</Empty>}
      {Boolean(items.data?.length) && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Clinic supply balances</caption>
            <thead>
              <tr>
                <th scope="col">Item / SKU</th>
                <th scope="col">Stock</th>
                <th scope="col">Reorder level</th>
                <th scope="col">Movements</th>
              </tr>
            </thead>
            <tbody>
              {items.data?.map((item) => (
                <tr key={item.item_id} className="border-t">
                  <td className="py-2">
                    {item.name}
                    <span className="block text-xs">{item.sku}</span>
                  </td>
                  <td>
                    {item.quantity} {item.low_stock && <Badge tone="amber">Low stock</Badge>}
                  </td>
                  <td>{item.reorder_at}</td>
                  <td>
                    <button
                      type="button"
                      aria-pressed={item.item_id === selected}
                      aria-label={`View movements for ${item.name}`}
                      onClick={() => select(item.item_id)}
                      className="text-blue-700 underline"
                    >
                      View
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {active && (
        <section className="space-y-2 border-t pt-3" aria-label="Stock movements">
          <h3 className="font-semibold">{active.name} movements</h3>
          {isAdmin && (
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                const form = event.currentTarget;
                const data = new FormData(form);
                adjust.mutate(
                  {
                    id: active.item_id,
                    change: Number(data.get('change')),
                    reason: String(data.get('reason')),
                  },
                  { onSuccess: () => form.reset() },
                );
              }}
            >
              <label>
                Quantity change
                <input
                  name="change"
                  className={inputClass}
                  type="number"
                  step={1}
                  min={-1000000}
                  max={1000000}
                  placeholder="+ receipt / - issue"
                  required
                />
              </label>
              <label>
                Reason
                <input name="reason" className={inputClass} maxLength={160} required />
              </label>
              <button className={buttonClass} disabled={adjust.isPending}>
                Record movement
              </button>
            </form>
          )}
          {history.data?.length === 0 && <Empty>No movements yet.</Empty>}
          <ul className="space-y-1 text-sm">
            {history.data?.map((event) => (
              <li key={event.movement_id}>
                {new Date(event.created_at).toLocaleString()} · {event.change > 0 ? '+' : ''}
                {event.change} · balance {event.balance} · {event.reason}
              </li>
            ))}
          </ul>
        </section>
      )}
    </Card>
  );
};
