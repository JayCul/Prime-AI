/**
 * Shared formatters.
 *
 * `money` existed as three identical copies, each with the same bug: the
 * dollar sign was prepended to the already-signed number, so a negative
 * rendered as "$-39,600" instead of "-$39,600". Visible on the Overview
 * page the moment a projection exceeded a zero approved budget.
 */

export function money(value: number): string {
  const rounded = Math.round(value);
  const sign = rounded < 0 ? "-" : "";
  return `${sign}$${Math.abs(rounded).toLocaleString()}`;
}

/** Explicit sign on both directions, for deltas where the direction is
 *  the point (a decision's cost impact, a re-plan's change). */
export function signedMoney(value: number): string {
  const rounded = Math.round(value);
  return `${rounded >= 0 ? "+" : "-"}$${Math.abs(rounded).toLocaleString()}`;
}
