import { ReactNode } from "react";
import { formatMoney } from "../../lib/format";

interface Entry {
	name?: ReactNode;
	value?: number | string | (number | string)[];
	color?: string;
	dataKey?: string | number;
	payload?: any;
}

interface Props {
	active?: boolean;
	payload?: Entry[];
	label?: ReactNode;
	/** value text, default: money */
	format?: (value: number, entry: Entry) => ReactNode;
	/** title above the rows (default: the label of the point) */
	title?: (label: ReactNode, payload: Entry[]) => ReactNode;
}

/**
 * Recharts tooltip in the app style (surface card, tokens, tabular numbers):
 *   <Tooltip content={<ChartTooltip />} />
 */
export function ChartTooltip({ active, payload, label, format, title }: Props) {
	if (!active || !payload || payload.length === 0) return null;
	return (
		<div className='min-w-[160px] rounded-xl border border-border bg-surface px-3 py-2 text-xs text-fg shadow-pop'>
			<div className='mb-1 font-semibold'>{title ? title(label, payload) : label}</div>
			<ul className='space-y-1'>
				{payload.map((entry, i) => (
					<li
						key={`${entry.dataKey ?? i}`}
						className='flex items-center justify-between gap-4'
					>
						<span className='flex items-center gap-1.5 text-muted'>
							<span
								aria-hidden
								className='h-2 w-2 rounded-full'
								style={{ background: entry.color }}
							/>
							{entry.name}
						</span>
						<span className='num sensitive font-semibold'>
							{format ? format(Number(entry.value) || 0, entry) : formatMoney(Number(entry.value) || 0)}
						</span>
					</li>
				))}
			</ul>
		</div>
	);
}

export default ChartTooltip;
