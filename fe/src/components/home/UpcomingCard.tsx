import { Link } from "react-router-dom";
import dayjs from "dayjs";
import { CalendarCheck } from "lucide-react";
import { FinancialOverview, UpcomingItem } from "../../models/financialOverview";
import { RequestState } from "../../hooks/useRequest";
import { UPCOMING_DAYS } from "../../constants/financialOverview";
import { describeDaysFrom } from "../../utils/financialOverview";
import { cn } from "../../lib/cn";
import { Badge } from "../ui/Badge";
import { Card, CardHeader } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { Money } from "../ui/Money";
import { CardState } from "./CardState";

const kinds: Record<UpcomingItem["type"], { label: string; link: string; tile: string }> = {
	EMI: { label: "EMI", link: "/liabilities", tile: "bg-danger/10 text-danger" },
	FD_MATURITY: { label: "FD maturity", link: "/fixed-deposits", tile: "bg-success/10 text-success" },
	PPF_MATURITY: { label: "PPF maturity", link: "/provident-funds", tile: "bg-warning/10 text-warning" },
};

interface Props {
	state: RequestState<FinancialOverview>;
	className?: string;
}

/** EMIs due and FDs / PPFs maturing in the next 30 days, soonest first. */
export function UpcomingCard({ state, className }: Props) {
	const data = state.data;
	const items = data?.upcoming || [];
	return (
		<Card className={className}>
			<CardHeader
				as='h2'
				title='Coming up'
				subtitle={`EMIs and maturities in the next ${UPCOMING_DAYS} days`}
			/>
			<CardState
				loading={state.loading}
				error={state.error}
				hasData={!!data}
				onRetry={state.reload}
				label='upcoming payments'
			>
				{items.length === 0 ? (
					<EmptyState
						compact
						bordered={false}
						icon={CalendarCheck}
						title='Nothing due'
						description={`No EMIs or FD maturities in the next ${UPCOMING_DAYS} days.`}
					/>
				) : (
					<ul className='divide-y divide-border'>
						{items.map((item) => {
							const kind = kinds[item.type] || kinds.FD_MATURITY;
							const date = dayjs(item.event_date);
							return (
								<li
									key={`${item.type}-${item.reference_id}`}
									data-testid='upcoming-item'
									data-type={item.type}
									className='flex items-center gap-3 py-3 first:pt-0 last:pb-0'
								>
									<span
										className={cn("grid h-12 w-12 shrink-0 place-content-center rounded-xl text-center leading-none", kind.tile)}
									>
										<span className='num font-display text-base font-semibold'>{date.format("DD")}</span>
										<span className='mt-0.5 text-[10px] font-semibold uppercase'>{date.format("MMM")}</span>
									</span>
									<div className='min-w-0 flex-1'>
										<Link
											to={kind.link}
											className='block truncate text-sm font-semibold text-fg hover:text-primary'
										>
											{item.name}
										</Link>
										<div className='mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted'>
											<span>
												{kind.label} · {describeDaysFrom(item.event_date, data?.as_of)}
											</span>
											{item.is_auto_pay && <Badge tone='info'>Auto-pay</Badge>}
										</div>
									</div>
									<Money
										value={item.amount}
										className='text-sm font-semibold text-fg'
									/>
								</li>
							);
						})}
					</ul>
				)}
			</CardState>
		</Card>
	);
}

export default UpcomingCard;
