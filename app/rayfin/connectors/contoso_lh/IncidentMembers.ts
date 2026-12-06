import { date, decimal, entity, role, text } from '@microsoft/rayfin-core';
import { Source } from '@microsoft/rayfin-connectors';

/** レイクハウスのテーブル incident_members（事件に含まれる異常と記録）。読み取りだけ。主キーは無い */
@role('authenticated', ['read'])
@entity()
export class IncidentMembers extends Source({ schema: 'dbo', table: 'incident_members' }) {
  @text() incident_id!: string;
  @text() domain!: string;
  @text() series!: string;
  @text({ optional: true }) keys?: string;
  @date() start!: Date;
  @date() end!: Date;
  @decimal({ optional: true }) peak?: number;
  @text() src!: string;
}
