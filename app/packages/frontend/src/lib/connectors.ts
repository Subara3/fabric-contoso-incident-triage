// #region rayfin:app-owned — copied verbatim by the Rayfin CLI; edit freely.
//-----------------------------------------------------------------------
// <copyright company="Microsoft Corporation">
//        Copyright (c) Microsoft Corporation.  All rights reserved.
//        Licensed under the MIT license. See LICENSE file in the project root for full license information.
// </copyright>
//-----------------------------------------------------------------------

import type {
  ConnectorConfigs,
  ConnectorsRuntime,
} from '@microsoft/rayfin-connectors';
// #endregion rayfin:app-owned

// 手で書いた配線（CLIの自動生成が connectorConfig 未定義で止まったため、この行より下は自分で管理する）
import {
  connectorConfig as contosoLhConfig,
  type ContosoLhSchema,
} from '../../../../rayfin/connectors/contoso_lh/schema';

export type AppConnectorsSchema = { contoso_lh: ContosoLhSchema };

export const connectorConfigs = {
  contoso_lh: contosoLhConfig,
} satisfies ConnectorConfigs<AppConnectorsSchema>;

export const connectorRuntimes: ConnectorsRuntime = {};
