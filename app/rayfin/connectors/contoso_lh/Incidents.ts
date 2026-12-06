import { boolean, date, decimal, entity, int, role, text } from '@microsoft/rayfin-core';
import { Source } from '@microsoft/rayfin-connectors';

/** レイクハウスのテーブル incidents（ノートブック05が作る）。読み取りだけ。主キーは無い */
@role('authenticated', ['read'])
@entity()
export class Incidents extends Source({ schema: 'dbo', table: 'incidents' }) {
  @text() incident_id!: string;
  @date() start!: Date;
  @date() end!: Date;
  @int() n_anomalies!: number;
  @int() n_domains!: number;
  @text() domains!: string;
  @text({ optional: true }) records?: string;
  @text() anomalies!: string;
  @decimal({ optional: true }) peak?: number;
  @boolean() corroborated!: boolean;
  @boolean() explained!: boolean;
}
