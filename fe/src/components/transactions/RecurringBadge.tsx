import { Repeat } from "lucide-react";

interface Props {
	/** name of the recurring transaction that posted the row */
	name?: string | null;
	/** tooltip text (e.g. the scheduled date) */
	title?: string;
}

/**
 * Small pill shown on transactions that were posted automatically by a
 * recurring transaction (salary, rent, SIP, ...).
 */
export default function RecurringBadge({ name, title }: Props) {
	return (
		<span
			title={title}
			className='inline-flex max-w-full items-center gap-1 whitespace-nowrap rounded-full border border-info/25 bg-info/10 px-2 py-0.5 text-[11px] font-semibold text-info'
		>
			<Repeat
				size={12}
				aria-hidden
			/>
			{name ? `Recurring · ${name}` : "Recurring"}
		</span>
	);
}
