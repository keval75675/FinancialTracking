import { CashFlowSnapshot } from "../../models/financialOverview";
import { cn } from "../../lib/cn";
import { Money } from "../ui/Money";
import { Skeleton } from "../ui/Skeleton";
import { formatSavingsRate } from "./homeUtils";

interface Props {
	item: CashFlowSnapshot | undefined;
	loading: boolean;
	className?: string;
}

/** Phone: this month's income / spent / saved in one white strip under the header. */
export function MonthSummaryStrip({ item, loading, className }: Props) {
	if (!item && !loading) return null;
	const cells = [
		{
			label: "Income",
			value: item ? (
				<Money
					value={item.summary.income}
					compact
					className='text-success'
				/>
			) : null,
		},
		{
			label: "Spent",
			value: item ? (
				<Money
					value={item.summary.expense}
					compact
					className='text-danger'
				/>
			) : null,
		},
		{ label: "Saved", value: item ? <span className='num'>{formatSavingsRate(item.summary.savings_rate)}</span> : null },
	];
	return (
		<div
			data-testid='month-summary'
			aria-label='This month'
			role='group'
			className={cn("grid grid-cols-3 divide-x divide-border rounded-card border border-border bg-surface py-3.5 shadow-card", className)}
		>
			{cells.map((cell) => (
				<div
					key={cell.label}
					className='px-2 text-center'
				>
					<div className='text-xs text-muted'>{cell.label}</div>
					<div className='mt-0.5 font-display text-[17px] font-semibold text-fg'>
						{cell.value ?? <Skeleton className='mx-auto mt-1 h-5 w-16' />}
					</div>
				</div>
			))}
		</div>
	);
}

export default MonthSummaryStrip;
