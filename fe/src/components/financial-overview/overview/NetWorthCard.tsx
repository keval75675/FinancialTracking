import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ChevronRight, Scale } from "lucide-react";
import { NetWorth } from "../../../models/financialOverview";
import { LIABILITIES_TAB_LINK } from "../../../constants/financialOverview";
import { buildNetWorthSegments, formatAmount } from "../../../utils/financialOverview";
import { formatDisplayDate } from "../../../utils/fixedDeposit";
import { getLiabilityType, pluralize } from "../../../utils/liability";

interface Props {
	netWorth: NetWorth;
	asOf: string;
}

const countWord: Record<string, string> = {
	BANK_ACCOUNTS: "account",
	FIXED_DEPOSITS: "deposit",
	PROVIDENT_FUNDS: "account",
	SAVING_SCHEMES: "scheme",
};

/** Net worth = bank accounts + investments - outstanding liabilities, as of today. */
export default function NetWorthCard({ netWorth, asOf }: Props) {
	const [showAccounts, setShowAccounts] = useState(false);
	const segments = buildNetWorthSegments(netWorth);
	const positive = segments.filter((x) => x.share > 0);
	const totalLiabilities = Number(netWorth.total_liabilities) || 0;

	return (
		<div
			data-testid='net-worth-card'
			className='rounded-2xl border border-slate-200 bg-white p-6 shadow-sm'
		>
			<div className='flex flex-wrap items-start justify-between gap-4'>
				<div>
					<div className='flex items-center gap-2 text-sm font-medium text-slate-500'>
						<Scale size={18} />
						Net Worth
					</div>
					<div
						data-testid='net-worth-value'
						className={`mt-2 text-4xl font-bold ${Number(netWorth.net_worth) < 0 ? "text-rose-600" : "text-slate-900"}`}
					>
						{formatAmount(netWorth.net_worth)}
					</div>
					<div className='mt-1 text-xs text-slate-500'>
						As of {formatDisplayDate(asOf)}
						{netWorth.prices_as_of && <> · investment prices as of {formatDisplayDate(netWorth.prices_as_of)}</>}
					</div>
				</div>

				<div className='grid grid-cols-2 gap-3 text-sm'>
					<div className='rounded-xl bg-emerald-50 px-4 py-3'>
						<div className='text-emerald-700'>Assets</div>
						<div
							data-testid='total-assets'
							className='mt-1 text-lg font-semibold text-emerald-800'
						>
							{formatAmount(netWorth.total_assets)}
						</div>
					</div>
					<div className='rounded-xl bg-rose-50 px-4 py-3'>
						<div className='text-rose-700'>Liabilities</div>
						<div
							data-testid='total-liabilities'
							className='mt-1 text-lg font-semibold text-rose-800'
						>
							{formatAmount(netWorth.total_liabilities)}
						</div>
					</div>
				</div>
			</div>

			{/* COMPOSITION */}
			{positive.length > 0 && (
				<div className='mt-6 flex h-3 w-full overflow-hidden rounded-full bg-slate-100'>
					{positive.map((segment) => (
						<div
							key={segment.value}
							title={`${segment.label}: ${segment.share}%`}
							className={segment.barClass}
							style={{ width: `${segment.share}%` }}
						/>
					))}
				</div>
			)}

			<div className='mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4'>
				{segments.map((segment) => (
					<div
						key={segment.value}
						data-testid='net-worth-segment'
						className='rounded-xl border border-slate-100 p-3'
					>
						<div className='flex items-center justify-between gap-2'>
							<Link
								to={segment.link}
								className='flex items-center gap-2 text-sm font-medium text-slate-600 hover:text-blue-600'
							>
								<span className={`h-2.5 w-2.5 rounded-full ${segment.barClass}`} />
								{segment.label}
							</Link>
							<span className='text-xs text-slate-400'>{segment.share}%</span>
						</div>
						<div className={`mt-1 font-semibold ${segment.amount < 0 ? "text-rose-600" : "text-slate-900"}`}>{formatAmount(segment.amount)}</div>
						<div className='text-xs text-slate-500'>{pluralize(segment.count, countWord[segment.value] || "holding")}</div>

						{segment.value === "BANK_ACCOUNTS" && netWorth.bank_accounts.length > 0 && (
							<>
								<button
									type='button'
									onClick={() => setShowAccounts((x) => !x)}
									className='mt-2 flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline'
								>
									{showAccounts ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
									{showAccounts ? "Hide accounts" : "Show accounts"}
								</button>
								{showAccounts && (
									<ul
										data-testid='bank-accounts'
										className='mt-2 space-y-1 text-xs'
									>
										{netWorth.bank_accounts.map((account) => (
											<li
												key={account.account_id}
												className='flex justify-between gap-2'
											>
												<span className='truncate text-slate-600'>{account.account_name}</span>
												<span className={Number(account.balance) < 0 ? "text-rose-600" : "text-slate-800"}>
													{formatAmount(account.balance)}
												</span>
											</li>
										))}
									</ul>
								)}
							</>
						)}
					</div>
				))}
			</div>

			{/* LIABILITIES */}
			{netWorth.liabilities.length > 0 && (
				<div className='mt-5 border-t border-slate-100 pt-4'>
					<div className='mb-2 flex items-center justify-between'>
						<span className='text-sm font-medium text-slate-600'>Outstanding Liabilities</span>
						<Link
							to={LIABILITIES_TAB_LINK}
							className='text-xs font-medium text-blue-600 hover:underline'
						>
							View liabilities
						</Link>
					</div>
					<div className='space-y-2'>
						{netWorth.liabilities.map((item) => {
							const type = getLiabilityType(item.liability_type);
							const share = totalLiabilities > 0 ? (Number(item.amount) / totalLiabilities) * 100 : 0;
							return (
								<div
									key={item.liability_type}
									data-testid='net-worth-liability'
								>
									<div className='flex justify-between text-sm'>
										<span className='text-slate-600'>
											{type.label} <span className='text-xs text-slate-400'>({item.count})</span>
										</span>
										<span className='font-medium text-slate-800'>{formatAmount(item.amount)}</span>
									</div>
									<div className='mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-100'>
										<div
											className={`h-full ${type.barClass}`}
											style={{ width: `${share}%` }}
										/>
									</div>
								</div>
							);
						})}
					</div>
				</div>
			)}
		</div>
	);
}
