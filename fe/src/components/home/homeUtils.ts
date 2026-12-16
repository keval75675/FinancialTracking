import { calculateChange, ChangeTone, getChangeTone, roundTo } from "../../utils/financialOverview";
import { formatMoney, formatPercent, MINUS } from "../../lib/format";

/** "Good morning" (before 12) / "Good afternoon" (before 5 pm) / "Good evening" */
export function greeting(now: Date = new Date()): string {
	const hour = now.getHours();
	if (hour < 12) return "Good morning";
	if (hour < 17) return "Good afternoon";
	return "Good evening";
}

export interface MoneyChange {
	/** "+₹3,000 (+8.6%)" · "−₹500 (−4.0%)" · "+₹800 (new)" · "No change" */
	text: string;
	/** "+8.6%" / "new" / "" (no change) - for the compact hero line */
	short: string;
	tone: ChangeTone;
	direction: "up" | "down" | "flat";
}

/** Change of an amount against the compared period; `higherIsBetter` false for expenses. */
export function describeMoneyChange(current: unknown, previous: unknown, higherIsBetter: boolean): MoneyChange {
	const change = calculateChange(current as number, previous as number);
	const tone = getChangeTone(change.amount, higherIsBetter);
	if (change.amount === 0) return { text: "No change", short: "No change", tone, direction: "flat" };
	const amount = `${change.amount > 0 ? "+" : MINUS}${formatMoney(Math.abs(change.amount))}`;
	const percent = change.percentage === null ? "new" : formatPercent(change.percentage, { sign: "always" });
	return { text: `${amount} (${percent})`, short: percent, tone, direction: change.amount > 0 ? "up" : "down" };
}

/** Savings rate change in points: "+6 pts" · "−2.5 pts" · null when a rate is missing */
export function describePointsChange(current?: number | string | null, previous?: number | string | null) {
	if (current === null || current === undefined || previous === null || previous === undefined) return null;
	const points = roundTo(Number(current) - Number(previous), 1);
	if (points === 0) return { text: "No change", points, tone: "neutral" as ChangeTone };
	return { text: `${points > 0 ? "+" : MINUS}${Math.abs(points)} pts`, points, tone: (points > 0 ? "good" : "bad") as ChangeTone };
}

/** "76%" / "—" without income */
export const formatSavingsRate = (value?: number | string | null) =>
	value === null || value === undefined || value === "" ? "—" : `${Math.round(Number(value) * 10) / 10}%`;
