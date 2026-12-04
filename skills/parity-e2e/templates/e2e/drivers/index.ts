import type { DriverClass } from './driver';
// import { LegacyDriver } from './legacy';
// import { NewDriver } from './new';

/** Driver name (targets.json "driver") -> implementation. */
export const drivers: Record<string, DriverClass> = {
  // legacy: LegacyDriver,
  // new: NewDriver,
};
