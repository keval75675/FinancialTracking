import { ArrowRight, CalendarRange } from "lucide-react";
import { CashFlowSnapshot, ReportPeriod } from "../../models/financialOverview";
import { formatDate } from "../../lib/format";
import { cn } from "../../lib/cn";
import { getPeriodLabel } from "../../utils/financialOverview";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Money } from "../ui/Money";
import { Skeleton } from "../ui/Skeleton";
import { CardState } from "./CardState";
import { ChangeText } from "./ChangeText";
import { describeMoneyChange, describePointsChange, formatSavingsRate } from "./homeUtils";

/** "1 Nov – 15 Nov 2025" / "21 Nov 2025" */
export const formatRange = (from?: string | null, to?: string | null) => {
	if (!from || !to) return "—";
	if (from === to) return formatDate(from);
	return from.slice(0, 4) === to.slice(0, 4) ? `${formatDate(from, "short")} – ${formatDate(to)}` : `${formatDate(from)} – ${formatDate(to)}`;
};

interface Props {
	item: CashFlowSnapshot | undefined;
	/** the period that is shown (title while loading) */
	period: ReportPeriod;
	loading: boolean;
	error: string;
	onRetry: () => void;
	/** opens the Income & Expense report of the period */
	onOpen: (period: ReportPeriod) => void;
	className?: string;
}

/** Income, expense and savings of one fixed period (this month / financial year so far) with the change. */
export function CashFlowCard({ item, period, loading, error, onRetry, onOpen, className }: Props) {
	if (!item) {
		if (!loading && !error) return null;
		return (
			<Card className={className}>
				<h2 className='font-display text-base font-semibold text-fg'>{getPeriodLabel(period)}</h2>
				<CardState
					loading={loading}
					error={error}
					hasData={false}
					onRetry={onRetry}
					label={getPeriodLabel(period).toLowerCase()}
					skeleton={
						<div className='mt-5 space-y-4'>
							<Skeleton className='h-5 w-full' />
							<Skeleton className='h-5 w-full' />
							<Skeleton className='h-5 w-full' />
						</div>
					}
				>
					{null}
				</CardState>
			</Card>
		);
	}

	const previous = item.comparison;
	const savings = Number(item.summary.savings) || 0;
	const rateChange = previous ? describePointsChange(item.summary.savings_rate, previous.savings_rate) : null;
	const rows = [
		{ label: "Income", value: item.summary.income, previous: previous?.income, higherIsBetter: true, tone: "text-success" },
		{ label: "Expense", value: item.summary.expense, previous: previous?.expense, higherIsBetter: false, tone: "text-danger" },
		{
			label: "Savings",
			value: item.summary.savings,
			previous: previous?.savings,
			higherIsBetter: true,
			tone: savings < 0 ? "text-danger" : "text-fg",
		},
	];

	return (
		<Card
			data-testid='cash-flow-card'
			className={cn("flex flex-col", className)}
		>
			<div className='flex items-start justify-between gap-3'>
				<div className='min-w-0'>
					<h2 className='font-display text-base font-semibold text-fg'>{getPeriodLabel(item.period)}</h2>
					<div className='num mt-0.5 flex items-center gap-1 text-[13px] text-muted'>
						<CalendarRange
							size={13}
							aria-hidden
						/>
						{formatRange(item.start_date, item.end_date)}
					</div>
				</div>
				<Button
					variant='ghost'
					size='sm'
					onClick={() => onOpen(item.period)}
					rightIcon={
						<ArrowRight
							size={14}
							aria-hidden
						/>
					}
					className='-mr-2 text-primary hover:text-primary'
				>
					View details
				</Button>
			</div>

			<dl className='mt-4 space-y-3'>
				{rows.map((row) => {
					const change = previous ? describeMoneyChange(row.value, row.previous, row.higherIsBetter) : null;
					return (
						<div
							key={row.label}
							className='flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5'
						>
							<dt className='text-sm text-muted'>{row.label}</dt>
							<dd className='text-right'>
								<Money
									value={row.value}
									className={cn("font-display text-[17px] font-semibold", row.tone)}
								/>
								{change && (
									<div>
										<ChangeText
											text={change.text}
											tone={change.tone}
											direction={change.direction}
										/>
									</div>
								)}
							</dd>
						</div>
					);
				})}
			</dl>

			<div className='mt-auto pt-4'>
				<div className='flex items-center justify-between border-t border-border pt-3 text-sm'>
					<span className='text-muted'>Savings rate</span>
					<span className='num font-semibold text-fg'>
						{formatSavingsRate(item.summary.savings_rate)}
						{rateChange && (
							<span
								data-testid='rate-change'
								data-tone={rateChange.tone}
								className={cn(
									"ml-2 text-xs",
									rateChange.tone === "good" ? "text-success" : rateChange.tone === "bad" ? "text-danger" : "text-muted",
								)}
							>
								{rateChange.text}
							</span>
						)}
					</span>
				</div>
				{previous && item.compare_start_date && (
					<div className='num mt-1 text-right text-xs text-subtle'>vs {formatRange(item.compare_start_date, item.compare_end_date)}</div>
				)}
			</div>
		</Card>
	);
}

export default CashFlowCard;
