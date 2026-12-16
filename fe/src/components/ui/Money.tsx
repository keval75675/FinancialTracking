import { HTMLAttributes } from "react";
import { cn } from "../../lib/cn";
import { formatMoney, MoneyOptions, toNumber } from "../../lib/format";
import { useTheme } from "../../theme";

export type MoneyTone = "none" | "auto" | "signed";

interface Props extends Omit<HTMLAttributes<HTMLSpanElement>, "children">, MoneyOptions {
	value: number | string | null | undefined;
	/**
	 * "none": text colour unchanged · "auto": positive amounts green (income) ·
	 * "signed": positive green, negative red
	 */
	tone?: MoneyTone;
	/** blurred when the user turns on "Hide amounts" (default true) */
	sensitive?: boolean;
}

/** An amount: ₹ symbol, Indian grouping, real minus sign, tabular digits, optional colour and privacy blur. */
export function Money({ value, tone = "none", sensitive = true, className, currency, decimals, compact, sign, numberFormat, ...rest }: Props) {
	const { prefs } = useTheme();
	const n = toNumber(value);
	const dataTone = n === null || n === 0 || tone === "none" ? "neutral" : n > 0 ? "success" : tone === "signed" ? "danger" : "neutral";
	const text = formatMoney(value, { currency, decimals, compact, sign, numberFormat: numberFormat ?? prefs.numberFormat });
	const full = compact ? formatMoney(value, { currency, decimals, sign, numberFormat: numberFormat ?? prefs.numberFormat }) : undefined;

	return (
		<span
			data-tone={dataTone}
			title={full && full !== text ? full : undefined}
			className={cn(
				"num whitespace-nowrap",
				dataTone === "success" && "text-success",
				dataTone === "danger" && "text-danger",
				sensitive && "sensitive",
				className,
			)}
			{...rest}
		>
			{text}
		</span>
	);
}

export default Money;
