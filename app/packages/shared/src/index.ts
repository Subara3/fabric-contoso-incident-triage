/** 画面とデータ定義で共有する型（packages/data の Judgment と形をそろえる） */
export interface JudgmentRecord {
  id: string;
  incident_id: string;
  verdict: 'real' | 'false_positive' | 'hold';
  note?: string;
  judged_by: string;
  judged_at: Date;
}

export type UniversalAppSchema = {
  Judgment: JudgmentRecord;
};
