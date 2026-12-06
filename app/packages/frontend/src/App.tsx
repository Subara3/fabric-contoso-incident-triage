import { useCallback, useEffect, useMemo, useState } from 'react';

import { useAuth } from './hooks/auth.context';
import { getRayfinClient } from './lib/rayfin-client';
import type { JudgmentRecord } from '@rayfin-app/shared';

/** レイクハウス contoso_lh のテーブル incidents の1行（ノートブック05が作る） */
interface Incident {
  incident_id: string;
  start: string;
  end: string;
  n_anomalies: number;
  n_domains: number;
  domains: string;
  records?: string | null;
  anomalies: string;
  corroborated: boolean | string;
  explained: boolean | string;
}

/** テーブル incident_members の1行（事件に含まれる異常と記録） */
interface Member {
  incident_id: string;
  domain: string;
  series: string;
  start: string;
  end: string;
  peak?: number | null;
  src: string;
}

type Verdict = JudgmentRecord['verdict'];
const VERDICTS: { value: Verdict; label: string; tone: string }[] = [
  { value: 'real', label: '本物', tone: 'bg-red-600' },
  { value: 'false_positive', label: '誤検知', tone: 'bg-slate-500' },
  { value: 'hold', label: '保留', tone: 'bg-amber-500' },
];
const LABEL: Record<string, string> = Object.fromEntries(VERDICTS.map((v) => [v.value, v.label]));
const yes = (v: unknown) => v === true || v === 'true' || v === 1 || v === '1';
const day = (v: unknown) => String(v ?? '').slice(0, 10);

type Filter = 'unexplained' | 'corroborated' | 'all';

function App() {
  const { session } = useAuth();
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [latest, setLatest] = useState<Record<string, JudgmentRecord>>({});
  const [filter, setFilter] = useState<Filter>('unexplained');
  const [openId, setOpenId] = useState<string | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [verdict, setVerdict] = useState<Verdict>('hold');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const client = await getRayfinClient();
      // コネクタ（レイクハウスの読み取り）は rayfin connector add で作る。型はそこで決まるので、ここでは緩く扱う
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const lh = (client.connectors as any).contoso_lh; // 型は connectors.ts の ContosoLhSchema
      const rows: Incident[] = await lh.Incidents.select([
        'incident_id', 'start', 'end', 'n_anomalies', 'n_domains', 'domains', 'records', 'anomalies', 'corroborated', 'explained',
      ]).first(1000).execute();
      setIncidents(rows);
      const js = await client.data.Judgment
        .select(['id', 'incident_id', 'verdict', 'note', 'judged_by', 'judged_at'])
        .first(5000)
        .execute();
      const map: Record<string, JudgmentRecord> = {};
      for (const j of js as JudgmentRecord[]) {
        const cur = map[j.incident_id];
        if (!cur || new Date(j.judged_at) > new Date(cur.judged_at)) map[j.incident_id] = j;
      }
      setLatest(map);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const shown = useMemo(() => {
    const r = incidents.filter((i) =>
      filter === 'all' ? true : filter === 'corroborated' ? yes(i.corroborated) : yes(i.corroborated) && !yes(i.explained),
    );
    // 裏付けあり → 新しい順
    return r.sort((a, b) => Number(yes(b.corroborated)) - Number(yes(a.corroborated)) || day(b.start).localeCompare(day(a.start)));
  }, [incidents, filter]);

  const done = shown.filter((i) => latest[i.incident_id]).length;
  const open = incidents.find((i) => i.incident_id === openId) ?? null;

  async function openIncident(id: string) {
    setOpenId(id);
    setVerdict(latest[id]?.verdict ?? 'hold');
    setNote(latest[id]?.note ?? '');
    setMembers([]);
    try {
      const client = await getRayfinClient();
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const lh = (client.connectors as any).contoso_lh; // 型は connectors.ts の ContosoLhSchema
      const rows: Member[] = await lh.IncidentMembers.select(['incident_id', 'domain', 'series', 'start', 'end', 'peak', 'src'])
        .where({ incident_id: { eq: id } })
        .first(500)
        .execute();
      setMembers(rows.sort((a, b) => day(a.start).localeCompare(day(b.start))));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function save() {
    if (!openId) return;
    setBusy(true);
    setError(null);
    try {
      const client = await getRayfinClient();
      const judgedBy = session?.user?.email || session?.user?.id || 'unknown';
      // 判定は上書きせず、毎回1行足す（あとから「いつ誰が変えたか」を追えるように）
      await client.data.Judgment.create({
        incident_id: openId,
        verdict,
        note: note.trim() || undefined,
        judged_by: judgedBy,
        judged_at: new Date(),
      });
      await load();
      setOpenId(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-6xl p-6 text-sm">
      <header className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold">Contoso Coffee 事件の仕分け</h1>
          <p className="text-slate-500">毎朝の検知がまとめた事件に、「本物」「誤検知」「保留」を付けます。誤検知の判定は、翌朝の検知の閾値に返ります。</p>
        </div>
        <div className="flex gap-1">
          {(
            [
              ['unexplained', '要確認（裏付けあり・記録で説明がつかない）'],
              ['corroborated', '裏付けあり'],
              ['all', 'すべて'],
            ] as [Filter, string][]
          ).map(([k, label]) => (
            <button
              key={k}
              onClick={() => setFilter(k)}
              className={`rounded px-3 py-1 ${filter === k ? 'bg-slate-800 text-white' : 'bg-slate-100 dark:bg-slate-800'}`}
            >
              {label}
            </button>
          ))}
        </div>
      </header>

      {error && <p className="mb-3 rounded bg-red-50 p-3 text-red-700">読み書きに失敗しました：{error}</p>}

      <p className="mb-2 text-slate-500">
        {shown.length}件のうち{done}件が判定済み
      </p>
      <table className="w-full border-collapse">
        <thead>
          <tr className="border-b text-left text-slate-500">
            <th className="py-2">期間</th>
            <th>証拠</th>
            <th>中身（異常の系列）</th>
            <th>会社の記録</th>
            <th>判定</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((i) => {
            const j = latest[i.incident_id];
            return (
              <tr
                key={i.incident_id}
                onClick={() => void openIncident(i.incident_id)}
                className="cursor-pointer border-b align-top hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <td className="py-2 whitespace-nowrap">
                  {day(i.start)}
                  <br />
                  <span className="text-slate-400">〜{day(i.end)}</span>
                </td>
                <td className="whitespace-nowrap">
                  {i.domains}
                  {yes(i.corroborated) && <span className="ml-1 rounded bg-blue-100 px-1 text-blue-700">証拠{i.n_domains}種類</span>}
                </td>
                <td className="max-w-md truncate" title={i.anomalies}>
                  {i.anomalies}
                </td>
                <td className="max-w-xs truncate text-slate-500" title={i.records ?? ''}>
                  {i.records || '―'}
                </td>
                <td className="whitespace-nowrap">
                  {j ? (
                    <span className={`rounded px-2 py-0.5 text-white ${VERDICTS.find((v) => v.value === j.verdict)?.tone}`}>
                      {LABEL[j.verdict]}
                    </span>
                  ) : (
                    <span className="text-slate-400">未判定</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      {open && (
        <div className="fixed inset-0 flex items-center justify-center bg-black/40 p-4" onClick={() => setOpenId(null)}>
          <div className="max-h-[90vh] w-full max-w-3xl overflow-auto rounded-lg bg-white p-5 dark:bg-slate-900" onClick={(e) => e.stopPropagation()}>
            <h2 className="mb-1 text-lg font-bold">
              {day(open.start)}〜{day(open.end)}　{open.domains}
            </h2>
            <p className="mb-3 text-slate-500">
              {open.incident_id}　会社の記録：{open.records || 'なし'}
            </p>
            <table className="mb-4 w-full border-collapse">
              <thead>
                <tr className="border-b text-left text-slate-500">
                  <th className="py-1">種類</th>
                  <th>部門</th>
                  <th>系列・記録</th>
                  <th>期間</th>
                  <th>点数</th>
                </tr>
              </thead>
              <tbody>
                {members.map((m, k) => (
                  <tr key={k} className="border-b">
                    <td className="py-1">{m.src}</td>
                    <td>{m.domain}</td>
                    <td>{m.series}</td>
                    <td className="whitespace-nowrap">
                      {day(m.start)}〜{day(m.end)}
                    </td>
                    <td>{m.peak ?? ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mb-3 flex gap-2">
              {VERDICTS.map((v) => (
                <button
                  key={v.value}
                  onClick={() => setVerdict(v.value)}
                  className={`rounded px-4 py-2 ${verdict === v.value ? `${v.tone} text-white` : 'bg-slate-100 dark:bg-slate-800'}`}
                >
                  {v.label}
                </button>
              ))}
            </div>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={1000}
              placeholder="メモ（例：季節の配送の山。毎年11月末に出る）"
              className="mb-3 h-20 w-full rounded border p-2 dark:bg-slate-800"
            />
            <div className="flex justify-end gap-2">
              <button onClick={() => setOpenId(null)} className="rounded px-4 py-2">
                閉じる
              </button>
              <button disabled={busy} onClick={() => void save()} className="rounded bg-slate-800 px-4 py-2 text-white disabled:opacity-50">
                {busy ? '保存中…' : '判定を保存'}
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}

export default App;
