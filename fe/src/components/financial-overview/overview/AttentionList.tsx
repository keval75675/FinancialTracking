import { Link } from "react-router-dom";
import { AlertTriangle, BellRing, CircleAlert, CircleCheck, Info } from "lucide-react";
import { AttentionItem } from "../../../models/financialOverview";
import { describeAttention, getAttentionLink, getAttentionSeverity } from "../../../utils/financialOverview";

interface Props {
	items: AttentionItem[];
	/** today of the API - "due in 3 days" is counted from it */
	asOf: string;
}

const severityIcon = {
	DANGER: AlertTriangle,
	WARNING: CircleAlert,
	INFO: Info,
};

/** Overdue / due soon EMIs, FDs past or near maturity, old holding prices - most important first. */
export default function AttentionList({ items, asOf }: Props) {
	return (
		<div className='rounded-2xl border border-slate-200 bg-white p-5 shadow-sm'>
			<h3 className='mb-3 flex items-center gap-2 font-semibold text-slate-800'>
				<BellRing size={18} />
				Needs Attention
				{items.length > 0 && <span className='rounded-full bg-rose-100 px-2 py-0.5 text-xs font-semibold text-rose-700'>{items.length}</span>}
			</h3>

			{items.length === 0 ? (
				<div className='flex items-center gap-2 rounded-xl bg-emerald-50 px-4 py-3 text-sm text-emerald-700'>
					<CircleCheck size={18} />
					All good - nothing needs your attention.
				</div>
			) : (
				<ul className='space-y-2'>
					{items.map((item, index) => {
						const severity = getAttentionSeverity(item.severity);
						const Icon = severityIcon[item.severity] || Info;
						const text = describeAttention(item, asOf);
						return (
							<li
								key={`${item.type}-${item.reference_id || index}`}
								data-testid='attention-item'
								data-type={item.type}
								className={`flex items-start gap-3 rounded-xl border px-4 py-3 ${severity.rowClass}`}
							>
								<Icon
									size={18}
									className={`mt-0.5 shrink-0 ${severity.iconClass}`}
								/>
								<div className='min-w-0 flex-1'>
									<div className='text-sm font-medium text-slate-800'>{text.title}</div>
									<div className='text-xs text-slate-600'>{text.detail}</div>
								</div>
								<Link
									to={getAttentionLink(item)}
									className='shrink-0 text-xs font-medium text-blue-600 hover:underline'
								>
									View
								</Link>
							</li>
						);
					})}
				</ul>
			)}
		</div>
	);
}
