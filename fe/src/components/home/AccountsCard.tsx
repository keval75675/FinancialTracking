import { Link } from "react-router-dom";
import { Wallet } from "lucide-react";
import { FinancialOverview } from "../../models/financialOverview";
import { RequestState } from "../../hooks/useRequest";
import { Card, CardHeader } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { Skeleton } from "../ui/Skeleton";
import { AccountCard } from "../hero/AccountCard";
import { AccountCarousel } from "../hero/AccountCarousel";
import { CardState } from "./CardState";

/** accounts shown on Home - the rest are on the Accounts page */
export const HOME_ACCOUNTS_LIMIT = 8;

/** card gradient: overdrawn / credit accounts graphite, the others rotate through the palette */
const variantOf = (balance: number, index: number): 1 | 2 | 3 | 4 => (balance < 0 ? 4 : (((index % 3) + 1) as 1 | 2 | 3));

interface Props {
	state: RequestState<FinancialOverview>;
	className?: string;
}

/** Bank account balances as bank-card tiles (swipe row on phones). */
export function AccountsCard({ state, className }: Props) {
	const accounts = state.data?.net_worth.bank_accounts || [];
	const shown = accounts.slice(0, HOME_ACCOUNTS_LIMIT);
	const more = accounts.length - shown.length;
	return (
		<Card className={className}>
			<CardHeader
				as='h2'
				title='Accounts'
				subtitle='Balances as of today'
				actions={
					<Link
						to='/settings/accounts'
						className='text-sm font-semibold text-primary hover:underline'
					>
						{more > 0 ? `See all ${accounts.length}` : "Manage"}
					</Link>
				}
			/>
			<CardState
				loading={state.loading}
				error={state.error}
				hasData={!!state.data}
				onRetry={state.reload}
				label='accounts'
				skeleton={
					<div className='flex gap-3 overflow-hidden'>
						{[0, 1, 2].map((i) => (
							<Skeleton
								key={i}
								className='h-[132px] w-[200px] shrink-0 rounded-[18px] md:flex-1'
							/>
						))}
					</div>
				}
			>
				{shown.length === 0 ? (
					<EmptyState
						compact
						bordered={false}
						icon={Wallet}
						title='No bank accounts yet'
						description='Add your bank accounts to see their balances here.'
						action={
							<Link
								to='/settings/accounts'
								className='text-sm font-semibold text-primary hover:underline'
							>
								Add an account
							</Link>
						}
					/>
				) : (
					<AccountCarousel label='Bank accounts'>
						{shown.map((account, index) => (
							<AccountCard
								key={account.account_id}
								name={account.account_name || "Account"}
								balance={account.balance}
								variant={variantOf(Number(account.balance) || 0, index)}
								caption={Number(account.balance) < 0 ? "Overdrawn / credit due" : undefined}
							/>
						))}
					</AccountCarousel>
				)}
			</CardState>
		</Card>
	);
}

export default AccountsCard;
