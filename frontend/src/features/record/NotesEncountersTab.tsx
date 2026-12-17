import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { recordApi } from '../../api/endpoints';
import type { Encounter } from '../../types/clinical';
import { Badge, Card, Empty, ErrorNote, buttonClass, ghostButtonClass, inputClass } from './ui';

const SOAP = ['subjective', 'objective', 'assessment', 'plan'] as const;
type Soap = Record<(typeof SOAP)[number], string>;
const EMPTY: Soap = { subjective: '', objective: '', assessment: '', plan: '' };

/** SOAP progress notes (3.9) with author and time; amendments keep the original. */
export const NotesTab: React.FC<{ patientId: number; isStaff: boolean }> = ({
  patientId,
  isStaff,
}) => {
  const qc = useQueryClient();
  const notes = useQuery({
    queryKey: ['record', patientId, 'notes'],
    queryFn: async () => (await recordApi.notes(patientId)).data,
  });
  const [draft, setDraft] = useState<Soap>(EMPTY);
  const [amends, setAmends] = useState<number | null>(null);
  const save = useMutation({
    mutationFn: () => recordApi.addNote(patientId, { ...draft, amends_note_id: amends }),
    onSuccess: () => {
      setDraft(EMPTY);
      setAmends(null);
      qc.invalidateQueries({ queryKey: ['record', patientId] });
    },
  });

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
      {isStaff && (
        <Card title={amends ? `Amend note #${amends}` : 'New SOAP note'}>
          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            {SOAP.map((key) => (
              <label key={key} className="block text-xs font-medium text-slate-700 capitalize">
                {key}
                <textarea
                  className={`${inputClass} mt-1`}
                  rows={2}
                  maxLength={5000}
                  value={draft[key]}
                  onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                />
              </label>
            ))}
            <div className="flex gap-2">
              <button className={buttonClass} disabled={save.isPending}>
                Sign note
              </button>
              {amends && (
                <button type="button" className={ghostButtonClass} onClick={() => setAmends(null)}>
                  Cancel amendment
                </button>
              )}
            </div>
            <ErrorNote error={save.error} />
          </form>
        </Card>
      )}
      <Card title="Progress notes">
        {(notes.data ?? []).length === 0 && <Empty>No notes yet.</Empty>}
        <ol className="space-y-3">
          {(notes.data ?? []).map((n) => (
            <li key={n.note_id} className="rounded-lg border border-slate-200 p-3 text-sm">
              <p className="text-[11px] text-slate-500">
                #{n.note_id} · {n.author_name} · {new Date(n.created_at).toLocaleString()}
                {n.amends_note_id && <> · amends #{n.amends_note_id}</>}
              </p>
              {SOAP.map((key) =>
                n[key] ? (
                  <p key={key}>
                    <span className="font-semibold uppercase text-[11px] text-slate-600">
                      {key[0]}:
                    </span>{' '}
                    {n[key]}
                  </p>
                ) : null,
              )}
              {isStaff && (
                <button
                  type="button"
                  className={`${ghostButtonClass} mt-2`}
                  onClick={() => {
                    setAmends(n.note_id);
                    setDraft({
                      subjective: n.subjective ?? '',
                      objective: n.objective ?? '',
                      assessment: n.assessment ?? '',
                      plan: n.plan ?? '',
                    });
                  }}
                >
                  Amend
                </button>
              )}
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
};

const EVENT_LABEL = {
  admit: 'Admitted',
  transfer: 'Transferred',
  discharge: 'Discharged',
  visit: 'Visit',
} as const;

/** Encounters and inpatient ADT: admit (A01), transfer (A02), discharge (A03). */
export const EncountersTab: React.FC<{ patientId: number; isStaff: boolean }> = ({
  patientId,
  isStaff,
}) => {
  const qc = useQueryClient();
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['record', patientId] });
    qc.invalidateQueries({ queryKey: ['hl7'] });
  };
  const encounters = useQuery({
    queryKey: ['record', patientId, 'encounters'],
    queryFn: async () => (await recordApi.encounters(patientId)).data,
  });
  const [form, setForm] = useState({
    encounter_class: 'outpatient' as Encounter['encounter_class'],
    location: '',
    reason: '',
  });
  const start = useMutation({
    mutationFn: () => recordApi.startEncounter(patientId, form),
    onSuccess: () => {
      setForm({ encounter_class: 'outpatient', location: '', reason: '' });
      refresh();
    },
  });
  const [moveTo, setMoveTo] = useState('');
  const transfer = useMutation({
    mutationFn: (id: number) => recordApi.transfer(id, moveTo),
    onSuccess: () => {
      setMoveTo('');
      refresh();
    },
  });
  const close = useMutation({
    mutationFn: (id: number) => recordApi.closeEncounter(id, 'home'),
    onSuccess: refresh,
  });

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_2fr]">
      {isStaff && (
        <Card title="Start encounter">
          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              start.mutate();
            }}
          >
            <select
              className={inputClass}
              aria-label="Encounter class"
              value={form.encounter_class}
              onChange={(e) =>
                setForm({
                  ...form,
                  encounter_class: e.target.value as Encounter['encounter_class'],
                })
              }
            >
              <option value="outpatient">Outpatient visit</option>
              <option value="inpatient">Inpatient admission (ADT^A01)</option>
              <option value="emergency">Emergency</option>
            </select>
            <input
              className={inputClass}
              aria-label="Location"
              placeholder={
                form.encounter_class === 'inpatient' ? 'Ward^Bed (required)' : 'Location'
              }
              required={form.encounter_class === 'inpatient'}
              value={form.location}
              maxLength={60}
              onChange={(e) => setForm({ ...form, location: e.target.value })}
            />
            <input
              className={inputClass}
              aria-label="Reason"
              placeholder="Reason"
              value={form.reason}
              maxLength={255}
              onChange={(e) => setForm({ ...form, reason: e.target.value })}
            />
            <button className={buttonClass} disabled={start.isPending}>
              Start
            </button>
            <ErrorNote error={start.error} />
          </form>
        </Card>
      )}
      <Card title="Encounters">
        {(encounters.data ?? []).length === 0 && <Empty>No encounters yet.</Empty>}
        <ul className="space-y-3">
          {(encounters.data ?? []).map((e) => (
            <li key={e.encounter_id} className="rounded-lg border border-slate-200 p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold capitalize">{e.encounter_class}</span>
                <Badge tone={e.status === 'in_progress' ? 'green' : 'slate'}>
                  {e.status === 'in_progress' ? 'in progress' : 'finished'}
                </Badge>
                <span className="text-xs text-slate-500">ENC{e.encounter_id}</span>
                {e.reason && <span className="text-xs text-slate-600">· {e.reason}</span>}
              </div>
              <ol className="mt-2 border-l-2 border-slate-200 pl-3 space-y-1">
                {(e.events ?? []).map((ev, i) => (
                  <li key={i} className="text-xs">
                    <span className="font-medium">{EVENT_LABEL[ev.event_type]}</span>
                    {ev.location && ` → ${ev.location}`}{' '}
                    <span className="text-slate-500">
                      {new Date(ev.occurred_at).toLocaleString()}
                    </span>
                  </li>
                ))}
              </ol>
              {isStaff && e.status === 'in_progress' && (
                <div className="mt-2 flex flex-wrap gap-2">
                  {e.encounter_class === 'inpatient' && (
                    <>
                      <input
                        className={`${inputClass} w-44`}
                        aria-label="New location"
                        placeholder="New ward^bed"
                        value={moveTo}
                        onChange={(ev) => setMoveTo(ev.target.value)}
                      />
                      <button
                        type="button"
                        className={ghostButtonClass}
                        disabled={!moveTo.trim() || transfer.isPending}
                        onClick={() => transfer.mutate(e.encounter_id)}
                      >
                        Transfer (A02)
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    className={ghostButtonClass}
                    disabled={close.isPending}
                    onClick={() => close.mutate(e.encounter_id)}
                  >
                    {e.encounter_class === 'inpatient' ? 'Discharge (A03)' : 'Close visit'}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
        <ErrorNote error={transfer.error || close.error} />
        {close.data && close.data.data.pending_coding > 0 && (
          <p className="text-xs text-amber-700">
            {close.data.data.pending_coding} diagnosis still needs coding: it is in the coding
            review list.
          </p>
        )}
      </Card>
    </div>
  );
};
