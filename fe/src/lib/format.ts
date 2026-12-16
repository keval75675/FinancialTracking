import dayjs from "dayjs";

/**
 * Formatting for money, numbers and dates - the one place that decides how amounts look.
 * Indian grouping by default (₹12,34,567 · ₹12.35 L · ₹1.25 Cr); the currency comes from the signed-in user.
 */

export type NumberFormatStyle = "indian" | "international";
export type SignDisplay = "auto" | "always" | "never";

export interface MoneyOptions {
	/** ISO code, default: the user's currency (localStorage user.currency) or INR */
	currency?: string;
	/** fraction digits; "auto" = 0 for whole amounts, 2 otherwise */
	decimals?: number | "auto";
	/** short form: ₹53.1 L / ₹1.25 Cr (indian) or ₹5.31 M (international) */
	compact?: boolean;
	/** "auto": only "−" for negatives, "always": also "+" for positives, "never": no sign (absolute value) */
	sign?: SignDisplay;
	numberFormat?: NumberFormatStyle;
}

/** the real minus sign (reads as "minus" in screen readers, same width as "+") */
export const MINUS = "\u2212";
export const EMPTY_VALUE = "—";

export function getUserCurrency(): string {
	try {
		const user = JSON.parse(localStorage.getItem("user") || "{}");
		return typeof user?.currency === "string" && user.currency.length >= 3 ? user.currency.toUpperCase() : "INR";
	} catch {
		return "INR";
	}
}

export const toNumber = (value: unknown): number | null => {
	if (value === null || value === undefined || value === "") return null;
	const n = typeof value === "number" ? value : Number(value);
	return Number.isFinite(n) ? n : null;
};

const localeOf = (style: NumberFormatStyle) => (style === "indian" ? "en-IN" : "en-US");

function currencySymbol(currency: string, locale: string) {
	try {
		const part = new Intl.NumberFormat(locale, { style: "currency", currency }).formatToParts(0).find((p) => p.type === "currency");
		return part?.value ?? currency;
	} catch {
		return currency;
	}
}

/** 1234567 -> "12.35 L" (indian) or "1.23 M" (international); below 1,000 the plain number */
export function formatCompactNumber(value: number, style: NumberFormatStyle = "indian"): string {
	const abs = Math.abs(value);
	const units: [number, string][] =
		style === "indian"
			? [
					[1e7, "Cr"],
					[1e5, "L"],
					[1e3, "K"],
				]
			: [
					[1e9, "B"],
					[1e6, "M"],
					[1e3, "K"],
				];
	for (const [size, unit] of units) {
		if (abs >= size) {
			const scaled = abs / size;
			const digits = scaled >= 100 ? 0 : scaled >= 10 ? 1 : 2;
			return `${Number(scaled.toFixed(digits))} ${unit}`;
		}
	}
	return new Intl.NumberFormat(localeOf(style), { maximumFractionDigits: 0 }).format(abs);
}

/** ₹1,85,000 · −₹640 · +₹1,842.50 · ₹53.1 L ; null / NaN -> "—" */
export function formatMoney(value: unknown, options: MoneyOptions = {}): string {
	const n = toNumber(value);
	if (n === null) return EMPTY_VALUE;
	const { currency = getUserCurrency(), decimals = "auto", compact = false, sign = "auto", numberFormat = "indian" } = options;
	const locale = localeOf(numberFormat);
	const abs = Math.abs(n);

	let body: string;
	if (compact && abs >= 1000) {
		body = `${currencySymbol(currency, locale)}${formatCompactNumber(abs, numberFormat)}`;
	} else {
		const digits = decimals === "auto" ? (Number.isInteger(Math.round(abs * 100) / 100) ? 0 : 2) : decimals;
		try {
			body = new Intl.NumberFormat(locale, {
				style: "currency",
				currency,
				minimumFractionDigits: digits,
				maximumFractionDigits: digits,
			}).format(abs);
		} catch {
			body = `${currency} ${abs.toFixed(digits)}`;
		}
	}

	if (sign === "never" || n === 0) return body;
	if (n < 0) return `${MINUS}${body}`;
	return sign === "always" ? `+${body}` : body;
}

/** 12.345 -> "12.3%" ; sign "always" -> "+12.3%" */
export function formatPercent(value: unknown, { decimals = 1, sign = "auto" as SignDisplay } = {}): string {
	const n = toNumber(value);
	if (n === null) return EMPTY_VALUE;
	const body = `${Math.abs(n).toFixed(decimals)}%`;
	if (n < 0 && sign !== "never") return `${MINUS}${body}`;
	if (n > 0 && sign === "always") return `+${body}`;
	return body;
}

export function formatNumber(value: unknown, { decimals = 0, numberFormat = "indian" as NumberFormatStyle } = {}): string {
	const n = toNumber(value);
	if (n === null) return EMPTY_VALUE;
	return new Intl.NumberFormat(localeOf(numberFormat), { minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(n);
}

export type DateStyle = "short" | "medium" | "long" | "month";

/** "2025-11-21" -> medium "21 Nov 2025", short "21 Nov", long "Friday, 21 November 2025", month "November 2025" */
export function formatDate(value: string | Date | null | undefined, style: DateStyle = "medium"): string {
	if (!value) return EMPTY_VALUE;
	const d = dayjs(value);
	if (!d.isValid()) return EMPTY_VALUE;
	switch (style) {
		case "short":
			return d.format("D MMM");
		case "long":
			return d.format("dddd, D MMMM YYYY");
		case "month":
			return d.format("MMMM YYYY");
		default:
			return d.format("D MMM YYYY");
	}
}

/** Today / Yesterday / Tomorrow / "18 Nov" (this year) / "18 Nov 2024" */
export function formatRelativeDay(value: string | Date | null | undefined, today: Date = new Date()): string {
	if (!value) return EMPTY_VALUE;
	const d = dayjs(value).startOf("day");
	if (!d.isValid()) return EMPTY_VALUE;
	const diff = d.diff(dayjs(today).startOf("day"), "day");
	if (diff === 0) return "Today";
	if (diff === -1) return "Yesterday";
	if (diff === 1) return "Tomorrow";
	return d.year() === today.getFullYear() ? d.format("D MMM") : d.format("D MMM YYYY");
}
