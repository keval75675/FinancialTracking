import { Link } from "react-router-dom";
import { CalendarClock, HandCoins, PiggyBank, ShieldCheck } from "lucide-react";
import { UpcomingItem } from "../../../models/financialOverview";
import { describeDaysFrom, formatAmount } from "../../../utils/financialOverview";
import { formatDisplayDate } from "../../../utils/fixedDeposit";

interface Props {
	items: UpcomingItem[];
	asOf: string;
	/** days ahead that are listed */
	days: number;
}

const kinds = {
	EMI: { label: "EMI", link: "/liabilities", icon: HandCoins, iconClass: "bg-rose-50 text-rose-600", amountClass: "text-rose-600" },
	FD_MATURITY: { label: "FD maturity", link: "/fixed-deposits", icon: PiggyBank, iconClass: "bg-teal-50 text-teal-600", amountClass: "text-teal-700" },
	PPF_MATURITY: { label: "PPF maturity", link: "/provident-funds", icon: ShieldCheck, iconClass: "bg-amber-50 text-amber-600", amountClass: "text-amber-700" },
};

/** EMIs due and FDs / PPFs maturing in the coming days, soonest first. */
export default function UpcomingList({ items, asOf, days }: Props) {
	return (
		<div className='rounded-2xl border border-slate-200 bg-white p-5 shadow-sm'>
			<h3 className='mb-3 flex items-center gap-2 font-semibold text-slate-800'>
				<CalendarClock size={18} />
				Next {days} Days
			</h3>

			{items.length === 0 ? (
				<div className='rounded-xl bg-slate-50 px-4 py-3 text-sm text-slate-500'>No EMIs or FD maturities in the next {days} days.</div>
			) : (
				<ul className='divide-y divide-slate-100'>
					{items.map((item) => {
						const kind = kinds[item.type] || kinds.FD_MATURITY;
						const Icon = kind.icon;
						return (
							<li
								key={`${item.type}-${item.reference_id}`}
								data-testid='upcoming-item'
								className='flex items-center gap-3 py-2.5'
							>
								<div className={`rounded-lg p-2 ${kind.iconClass}`}>
									<Icon size={16} />
								</div>
								<div className='min-w-0 flex-1'>
									<Link
										to={kind.link}
										className='block truncate text-sm font-medium text-slate-800 hover:text-blue-600'
									>
										{item.name}
									</Link>
									<div className='text-xs text-slate-500'>
										{kind.label} · {formatDisplayDate(item.event_date)} ({describeDaysFrom(item.event_date, asOf)})
										{item.is_auto_pay && (
											<span className='ml-2 rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700'>Auto-pay</span>
										)}
									</div>
								</div>
								<div className={`text-sm font-semibold ${kind.amountClass}`}>{formatAmount(item.amount)}</div>
							</li>
						);
					})}
				</ul>
			)}
		</div>
	);
}
