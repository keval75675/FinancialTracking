import { Link } from "react-router-dom";
import { Target } from "lucide-react";
import { RequestState } from "../../hooks/useRequest";
import { HomeBudgets } from "../../hooks/useHome";
import { BudgetItemStatus } from "../../models/budget";
import { formatLineName } from "../../utils/budget";
import { pluralize } from "../../utils/liability";
import { Card, CardHeader } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { Money } from "../ui/Money";
import { Progress } from "../ui/Progress";
import { Tone } from "../ui/tone";
import { CardState } from "./CardState";

/** category lines shown - the ones closest to (or over) their limit */
export const HOME_BUDGET_LINES = 4;

const statusTone: Record<BudgetItemStatus, Tone> = { ON_TRACK: "primary", WARNING: "warning", EXCEEDED: "danger" };

interface Props {
	state: RequestState<HomeBudgets>;
	className?: string;
}

/** The running budget: the category lines that are closest to their limit. */
export function BudgetsCard({ state, className }: Props) {
	const report = state.data?.report;
	const others = Math.max(0, (state.data?.budgets.length || 0) - 1);
	const lines = report ? [...report.items].sort((a, b) => Number(b.percentage_used) - Number(a.percentage_used)).slice(0, HOME_BUDGET_LINES) : [];

	return (
		<Card className={className}>
			<CardHeader
				as='h2'
				title='Budgets'
				subtitle={report ? `${report.budget_name} · ${pluralize(report.period.days_remaining, "day")} left` : "This period"}
				actions={
					<Link
						to='/budgets'
						className='text-sm font-semibold text-primary hover:underline'
					>
						All budgets
					</Link>
				}
			/>
			<CardState
				loading={state.loading}
				error={state.error}
				hasData={!!state.data}
				onRetry={state.reload}
				label='budgets'
			>
				{!report ? (
					<EmptyState
						compact
						bordered={false}
						icon={Target}
						title='No budget running'
						description='Plan how much to spend per category and get a nudge before you overspend.'
						action={
							<Link
								to='/budgets'
								className='text-sm font-semibold text-primary hover:underline'
							>
								Create a budget
							</Link>
						}
					/>
				) : (
					<>
						<ul className='space-y-4'>
							{lines.map((line) => {
								const name = formatLineName(line.category_name, line.subcategory_name);
								return (
									<li
										key={line.id}
										data-testid='budget-line'
										data-status={line.status}
									>
										<div className='mb-1.5 flex items-baseline justify-between gap-3 text-[13px]'>
											<span className='truncate font-semibold text-fg'>{name}</span>
											<span className='shrink-0 text-muted'>
												<Money
													value={line.spent_amount}
													className='font-semibold text-fg'
												/>{" "}
												/ <Money value={line.planned_amount} />
											</span>
										</div>
										<Progress
											value={Number(line.percentage_used)}
											tone={statusTone[line.status] || "primary"}
											size='sm'
											label={`${name} spent`}
										/>
									</li>
								);
							})}
						</ul>
						{others > 0 && (
							<Link
								to='/budgets'
								className='mt-4 block text-[13px] font-semibold text-primary hover:underline'
							>
								+ {pluralize(others, "more budget")}
							</Link>
						)}
					</>
				)}
			</CardState>
		</Card>
	);
}

export default BudgetsCard;
