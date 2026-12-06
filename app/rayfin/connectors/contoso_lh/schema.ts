// Source: contoso_lh (fabric-sqlanalytics)
import type { GraphQLBackedConnector } from '@microsoft/rayfin-connector-fabric-graphql';
import type { ConnectorConfig } from '@microsoft/rayfin-connectors';

import { IncidentMembers } from './IncidentMembers.js';
import { Incidents } from './Incidents.js';

export { IncidentMembers } from './IncidentMembers.js';
export { Incidents } from './Incidents.js';

export const connectorConfig = {
  connector: 'fabric-sqlanalytics',
  operations: ['read'],
  entities: { Incidents, IncidentMembers },
} as const satisfies ConnectorConfig;

export type ContosoLhSchema = GraphQLBackedConnector<
  { Incidents: typeof Incidents; IncidentMembers: typeof IncidentMembers },
  typeof connectorConfig
>;

export const schema = [Incidents, IncidentMembers];
