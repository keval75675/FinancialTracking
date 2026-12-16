import { Link } from "react-router-dom";
import { AlertTriangle, ChevronRight, CircleAlert, CircleCheck, Info } from "lucide-react";
import { AttentionItem, FinancialOverview } from "../../models/financialOverview";
import { RequestState } from "../../hooks/useRequest";
import { describeAttention, getAttentionLink } from "../../utils/financialOverview";
import { cn } from "../../lib/cn";
import { Badge } from "../ui/Badge";
import { Card, CardHeader } from "../ui/Card";
import { Tone } from "../ui/tone";
import { CardState } from "./CardState";

const severities: Record<AttentionItem["severity"], { tone: Tone; icon: typeof Info; tile: string }> = {
	DANGER: { tone: "danger", icon: AlertTriangle, tile: "bg-danger/10 text-danger" },
	WARNING: { tone: "warning", icon: CircleAlert, tile: "bg-warning/10 text-warning" },
	INFO: { tone: "info", icon: Info, tile: "bg-info/10 text-info" },
};

interface Props {
	state: RequestState<FinancialOverview>;
	className?: string;
}

/** Overdue / due EMIs, FDs and PPFs to act on, old prices - most important first. */
export function AttentionCard({ state, className }: Props) {
	const data = state.data;
	const items = data?.attention || [];
	return (
		<Card className={className}>
			<CardHeader
				as='h2'
				title={
					<span className='flex items-center gap-2'>
						Needs attention
						{items.length > 0 && (
							<Badge
								tone='danger'
								aria-label={`${items.length} items`}
							>
								{items.length}
							</Badge>
						)}
					</span>
				}
				subtitle='EMIs, deposits and prices to look at'
			/>
			<CardState
				loading={state.loading}
				error={state.error}
				hasData={!!data}
				onRetry={state.reload}
				label='what needs attention'
			>
				{items.length === 0 ? (
					<div className='flex items-center gap-2.5 rounded-xl bg-success/10 px-4 py-3 text-sm font-medium text-success'>
						<CircleCheck
							size={18}
							aria-hidden
						/>
						All good - nothing needs your attention.
					</div>
				) : (
					<ul className='-mx-2 space-y-1'>
						{items.map((item, index) => {
							const severity = severities[item.severity] || severities.INFO;
							const Icon = severity.icon;
							const text = describeAttention(item, data?.as_of);
							return (
								<li
									key={`${item.type}-${item.reference_id || index}`}
									data-testid='attention-item'
									data-type={item.type}
									data-tone={severity.tone}
									className='flex items-start gap-3 rounded-xl px-2 py-2.5 transition hover:bg-surface-2'
								>
									<span className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-xl", severity.tile)}>
										<Icon
											size={17}
											aria-hidden
										/>
									</span>
									<div className='min-w-0 flex-1'>
										<div className='text-sm font-semibold text-fg'>{text.title}</div>
										<div className='sensitive mt-0.5 text-xs text-muted'>{text.detail}</div>
									</div>
									<Link
										to={getAttentionLink(item)}
										className='mt-1.5 inline-flex shrink-0 items-center gap-0.5 text-xs font-semibold text-primary hover:underline'
									>
										View
										<ChevronRight
											size={14}
											aria-hidden
										/>
									</Link>
								</li>
							);
						})}
					</ul>
				)}
			</CardState>
		</Card>
	);
}

export default AttentionCard;
