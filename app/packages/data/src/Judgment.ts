import { date, entity, role, set, text, uuid } from '@microsoft/rayfin-core';

/**
 * 担当者が事件に付けた判定。verdict は real（本物）/ false_positive（誤検知）/ hold（保留）。
 * GraphQL の列挙値は英数字しか使えないので、日本語にはしない。
 * 同じ事件に何度でも付けられる（ノートブック07は、事件ごとにいちばん新しい判定を使う）。
 * チームで同じ一覧を見るので、ログインした人は全員が読み書きできる。
 * 文字の列には必ず max を付ける（付けないと NVARCHAR(MAX) になり、公開後に API が落ちる）。
 */
@entity()
@role('authenticated', '*')
export class Judgment {
  @uuid() id!: string;
  @text({ min: 1, max: 64 }) incident_id!: string;
  @set('real', 'false_positive', 'hold') verdict!: 'real' | 'false_positive' | 'hold';
  @text({ optional: true, max: 1000 }) note?: string;
  @text({ max: 254 }) judged_by!: string;
  @date() judged_at!: Date;
}
