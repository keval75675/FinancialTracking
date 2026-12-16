import { Link } from "react-router-dom";
import { ArrowLeftRight, Plus } from "lucide-react";
import { RequestState } from "../../hooks/useRequest";
import { categoryVisual } from "../../lib/categoryVisual";
import { formatRelativeDay } from "../../lib/format";
import { Button } from "../ui/Button";
import { Card, CardHeader } from "../ui/Card";
import { CategoryIcon } from "../ui/CategoryIcon";
import { EmptyState } from "../ui/EmptyState";
import { Money } from "../ui/Money";
import { CardState } from "./CardState";

interface Props {
	state: RequestState<any[]>;
	onAdd: () => void;
	className?: string;
}

/** The latest transactions with a link to the full list. */
export function RecentTransactionsCard({ state, onAdd, className }: Props) {
	const items = state.data || [];
	return (
		<Card className={className}>
			<CardHeader
				as='h2'
				title='Recent transactions'
				actions={
					<Link
						to='/transactions'
						className='text-sm font-semibold text-primary hover:underline'
					>
						View all
					</Link>
				}
			/>
			<CardState
				loading={state.loading}
				error={state.error}
				hasData={!!state.data}
				onRetry={state.reload}
				label='recent transactions'
			>
				{items.length === 0 ? (
					<EmptyState
						compact
						bordered={false}
						icon={ArrowLeftRight}
						title='No transactions yet'
						description='Add one, or import a bank statement.'
						action={
							<Button
								size='sm'
								onClick={onAdd}
								leftIcon={
									<Plus
										size={15}
										aria-hidden
									/>
								}
							>
								Add transaction
							</Button>
						}
					/>
				) : (
					<ul className='divide-y divide-border'>
						{items.map((txn) => {
							const visual = categoryVisual(txn.category_name, txn.amount, txn.description);
							return (
								<li
									key={txn.id}
									data-testid='recent-transaction'
									className='flex items-center gap-3 py-3 first:pt-0 last:pb-0'
								>
									<CategoryIcon
										icon={visual.icon}
										tone={visual.tone}
									/>
									<div className='min-w-0 flex-1'>
										<div className='truncate text-sm font-semibold text-fg'>{txn.description || "—"}</div>
										<div className='truncate text-xs text-muted'>
											{[formatRelativeDay(txn.txn_date), txn.category_name, txn.account_name].filter(Boolean).join(" · ")}
										</div>
									</div>
									<Money
										value={txn.amount}
										tone='auto'
										sign='always'
										className='text-sm font-semibold'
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

export default RecentTransactionsCard;
