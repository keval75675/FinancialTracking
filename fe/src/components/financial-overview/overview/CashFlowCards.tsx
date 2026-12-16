import { ArrowRight, CalendarRange } from "lucide-react";
import { CashFlowSnapshot, ReportPeriod } from "../../../models/financialOverview";
import { describeRateChange, formatAmount, formatDateRange, formatRate, getPeriodLabel } from "../../../utils/financialOverview";
import ChangeIndicator, { changeToneClass } from "../ChangeIndicator";

interface Props {
	items: CashFlowSnapshot[];
	/** opens the Income & Expense tab with the period */
	onOpen: (period: ReportPeriod) => void;
}

/** Income / expense of this month and of the financial year so far - fixed periods, no filter. */
export default function CashFlowCards({ items, onOpen }: Props) {
	return (
		<div className='grid gap-4 lg:grid-cols-2'>
			{items.map((item) => (
				<CashFlowCard
					key={item.period}
					item={item}
					onOpen={onOpen}
				/>
			))}
		</div>
	);
}

function CashFlowCard({ item, onOpen }: { item: CashFlowSnapshot; onOpen: (period: ReportPeriod) => void }) {
	const previous = item.comparison;
	const rateChange = previous ? describeRateChange(item.summary.savings_rate, previous.savings_rate) : null;
	const savings = Number(item.summary.savings) || 0;

	const rows = [
		{ label: "Income", value: item.summary.income, previous: previous?.income, higherIsBetter: true, valueClass: "text-emerald-600" },
		{ label: "Expense", value: item.summary.expense, previous: previous?.expense, higherIsBetter: false, valueClass: "text-rose-600" },
		{
			label: "Savings",
			value: item.summary.savings,
			previous: previous?.savings,
			higherIsBetter: true,
			valueClass: savings < 0 ? "text-rose-600" : "text-blue-600",
		},
	];

	return (
		<div
			data-testid='cash-flow-card'
			className='rounded-2xl border border-slate-200 bg-white p-5 shadow-sm'
		>
			<div className='flex items-start justify-between gap-3'>
				<div>
					<h3 className='font-semibold text-slate-800'>{getPeriodLabel(item.period)}</h3>
					<div className='mt-0.5 flex items-center gap-1 text-xs text-slate-500'>
						<CalendarRange size={13} />
						{formatDateRange(item.start_date, item.end_date)}
					</div>
				</div>
				<button
					type='button'
					onClick={() => onOpen(item.period)}
					className='flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-blue-600 hover:bg-blue-50'
				>
					View details
					<ArrowRight size={14} />
				</button>
			</div>

			<div className='mt-4 space-y-3'>
				{rows.map((row) => (
					<div
						key={row.label}
						className='flex flex-wrap items-baseline justify-between gap-2'
					>
						<span className='text-sm text-slate-500'>{row.label}</span>
						<div className='text-right'>
							<div className={`font-semibold ${row.valueClass}`}>{formatAmount(row.value)}</div>
							{previous && (
								<ChangeIndicator
									current={row.value}
									previous={row.previous}
									higherIsBetter={row.higherIsBetter}
								/>
							)}
						</div>
					</div>
				))}
			</div>

			<div className='mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-sm'>
				<span className='text-slate-500'>Savings rate</span>
				<span className='font-semibold text-slate-800'>
					{formatRate(item.summary.savings_rate)}
					{rateChange && (
						<span
							className={`ml-2 text-xs font-medium ${changeToneClass[rateChange.points > 0 ? "good" : rateChange.points < 0 ? "bad" : "neutral"]}`}
						>
							{rateChange.text}
						</span>
					)}
				</span>
			</div>
			{previous && item.compare_start_date && (
				<div className='mt-1 text-right text-xs text-slate-400'>vs {formatDateRange(item.compare_start_date, item.compare_end_date)}</div>
			)}
		</div>
	);
}
