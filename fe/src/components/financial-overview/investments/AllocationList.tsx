import { ReactNode } from "react";
import { ALLOCATION_BAR_CLASSES } from "../../../constants/financialOverview";
import { clampPercentage } from "../../../utils/budget";
import { formatAmount } from "../../../utils/financialOverview";

export interface AllocationListItem {
	key: string;
	label: string;
	/** e.g. the account type, "3 holdings" */
	detail?: string;
	amount: number;
	share_percentage: number;
}

interface Props {
	title: string;
	icon: ReactNode;
	/** what the share is of, e.g. "of the funds" */
	shareOf: string;
	items: AllocationListItem[];
	emptyText: string;
	testId: string;
}

/** Value and share per account / fund category / stock sector, biggest first. */
export default function AllocationList({ title, icon, shareOf, items, emptyText, testId }: Props) {
	return (
		<div
			data-testid={testId}
			className='rounded-2xl border border-slate-200 bg-white p-5 shadow-sm'
		>
			<div className='mb-4'>
				<h3 className='flex items-center gap-2 font-semibold text-slate-800'>
					{icon}
					{title}
				</h3>
				<p className='text-xs text-slate-500'>Share {shareOf}</p>
			</div>

			{items.length === 0 ? (
				<p className='py-6 text-center text-sm text-slate-500'>{emptyText}</p>
			) : (
				<ul className='space-y-3'>
					{items.map((item, index) => (
						<li
							key={item.key}
							data-testid='allocation-item'
						>
							<div className='flex items-baseline justify-between gap-2'>
								<span className='min-w-0 truncate text-sm font-medium text-slate-700'>
									{item.label}
									{item.detail && <span className='ml-1 text-xs font-normal text-slate-400'>{item.detail}</span>}
								</span>
								<span className='shrink-0 text-sm font-semibold text-slate-900'>{formatAmount(item.amount)}</span>
							</div>
							<div className='mt-1 flex items-center gap-2'>
								<div className='h-1.5 w-full overflow-hidden rounded-full bg-slate-100'>
									<div
										className={`h-full ${ALLOCATION_BAR_CLASSES[index % ALLOCATION_BAR_CLASSES.length]}`}
										style={{ width: `${clampPercentage(item.share_percentage)}%` }}
									/>
								</div>
								<span className='w-12 shrink-0 text-right text-xs text-slate-500'>{Number(item.share_percentage).toFixed(1)}%</span>
							</div>
						</li>
					))}
				</ul>
			)}
		</div>
	);
}
