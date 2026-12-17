import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { recordApi } from '../../api/endpoints';
import { OrderDetail, StatusBadge } from '../ris/OrderDetail';
import { Card, Empty, ErrorNote, buttonClass, inputClass } from './ui';

/** Orders for one patient: CPOE for imaging, lab and rehab, plus results and reports. */
export const OrdersTab: React.FC<{ patientId: number; canOrder: boolean }> = ({
  patientId,
  canOrder,
}) => {
  const qc = useQueryClient();
  const orders = useQuery({
    queryKey: ['orders', { patient_id: patientId }],
    queryFn: async () => (await recordApi.orders({ patient_id: patientId })).data,
  });
  const catalogue = useQuery({
    queryKey: ['order-catalogue'],
    queryFn: async () => (await recordApi.catalogue()).data,
    enabled: canOrder,
  });
  const [form, setForm] = useState({ code: '', priority: 'routine', indication: '' });
  const [selected, setSelected] = useState<number | null>(null);
  const place = useMutation({
    mutationFn: async () => (await recordApi.placeOrder(patientId, form)).data,
    onSuccess: (order) => {
      setForm({ code: '', priority: 'routine', indication: '' });
      setSelected(order.order_id);
      qc.invalidateQueries({ queryKey: ['orders'] });
      qc.invalidateQueries({ queryKey: ['record', patientId] });
    },
  });
  const chosen = (catalogue.data ?? []).find((c) => c.code === form.code);
  const groups = ['imaging', 'lab', 'rehab'] as const;

  return (
    <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
      <div className="space-y-4">
        {canOrder && (
          <Card title="New order">
            <form
              className="space-y-2"
              onSubmit={(e) => {
                e.preventDefault();
                place.mutate();
              }}
            >
              <select
                className={inputClass}
                aria-label="Order item"
                required
                value={form.code}
                onChange={(e) => setForm({ ...form, code: e.target.value })}
              >
                <option value="">Choose a test or procedure…</option>
                {groups.map((g) => (
                  <optgroup key={g} label={g[0].toUpperCase() + g.slice(1)}>
                    {(catalogue.data ?? [])
                      .filter((c) => c.category === g)
                      .map((c) => (
                        <option key={c.code} value={c.code}>
                          {c.display} ({c.code})
                        </option>
                      ))}
                  </optgroup>
                ))}
              </select>
              {chosen && (
                <p className="text-[11px] text-slate-500">
                  {chosen.modality && `${chosen.modality} · ${chosen.duration} min · `}
                  {chosen.unit && `Result unit ${chosen.unit} · `}
                  {chosen.price} EGP
                </p>
              )}
              <select
                className={inputClass}
                aria-label="Priority"
                value={form.priority}
                onChange={(e) => setForm({ ...form, priority: e.target.value })}
              >
                <option value="routine">Routine</option>
                <option value="urgent">Urgent</option>
                <option value="stat">STAT</option>
              </select>
              <textarea
                className={inputClass}
                aria-label="Clinical indication"
                placeholder="Clinical indication / reason for the study"
                rows={2}
                maxLength={2000}
                value={form.indication}
                onChange={(e) => setForm({ ...form, indication: e.target.value })}
              />
              <button className={buttonClass} disabled={place.isPending}>
                Place order (sends ORM^O01)
              </button>
              <ErrorNote error={place.error} />
            </form>
          </Card>
        )}
        <Card title="Orders">
          {(orders.data ?? []).length === 0 && <Empty>No orders yet.</Empty>}
          <ul className="divide-y divide-slate-100">
            {(orders.data ?? []).map((o) => (
              <li key={o.order_id}>
                <button
                  type="button"
                  onClick={() => setSelected(o.order_id)}
                  className={`w-full py-2 text-left text-sm hover:bg-slate-50 ${
                    selected === o.order_id ? 'bg-blue-50' : ''
                  }`}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-medium">{o.display}</span>
                    <StatusBadge status={o.status} />
                  </span>
                  <span className="text-[11px] text-slate-500">
                    {o.category} · {new Date(o.ordered_at).toLocaleDateString()}
                    {o.accession_number && ` · ${o.accession_number}`}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      <div>
        {selected ? (
          <OrderDetail orderId={selected} />
        ) : (
          <Empty>Select an order to see its status, results and report.</Empty>
        )}
      </div>
    </div>
  );
};
