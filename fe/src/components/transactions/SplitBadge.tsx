import { Split } from "lucide-react";

interface Props {
	/** number of parts in the split */
	count?: number | null;
	/** tooltip text (e.g. total amount or the list of parts) */
	title?: string;
	/** red outline when the split does not add up */
	invalid?: boolean;
	onClick?: () => void;
}

/**
 * Small pill shown wherever a transaction is (or will be) split across
 * several categories - transaction table, bulk add grid and import preview.
 */
export default function SplitBadge({ count, title, invalid = false, onClick }: Props) {
	const classes = invalid ? "border border-danger/40 bg-danger/10 text-danger" : "border border-warning/25 bg-warning/10 text-warning";
	const label = count ? `Split (${count})` : "Split";

	const content = (
		<>
			<Split
				size={12}
				aria-hidden
			/>
			{label}
		</>
	);

	if (onClick) {
		return (
			<button
				type='button'
				onClick={onClick}
				title={title}
				data-tone={invalid ? "danger" : "warning"}
				className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold hover:opacity-80 ${classes}`}
			>
				{content}
			</button>
		);
	}

	return (
		<span
			title={title}
			data-tone={invalid ? "danger" : "warning"}
			className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold ${classes}`}
		>
			{content}
		</span>
	);
}
