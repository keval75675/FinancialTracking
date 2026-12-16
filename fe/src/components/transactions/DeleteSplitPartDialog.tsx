import { AlertTriangle } from "lucide-react";
import { Button, ResponsiveDialog } from "../ui";
import { formatCurrency } from "../../utils/format";

interface Props {
	open: boolean;
	/** The split part the user asked to delete. */
	transaction: {
		description: string;
		amount: number;
		split_count?: number | null;
		split_total?: number | null;
	} | null;
	loading?: boolean;
	onDeletePart: () => void | Promise<void>;
	onDeleteGroup: () => void | Promise<void>;
	onCancel: () => void;
}

/**
 * Asked when deleting a transaction that is one part of a split:
 * remove only this part, or the whole original transaction (all parts).
 */
export default function DeleteSplitPartDialog({ open, transaction, loading = false, onDeletePart, onDeleteGroup, onCancel }: Props) {
	if (!transaction) return null;

	const count = transaction.split_count || 0;
	const remaining = Math.max(count - 1, 0);

	return (
		<ResponsiveDialog
			open={open}
			onOpenChange={(next) => {
				if (!next && !loading) onCancel();
			}}
			title='Delete split transaction'
			size='lg'
			role='alertdialog'
			aria-label='Delete split transaction'
			closeOnOverlay={!loading}
			closeOnEscape={!loading}
			showCloseButton={false}
			footer={
				<div className='flex flex-col-reverse gap-2 sm:flex-row sm:flex-wrap sm:justify-end'>
					<Button
						variant='secondary'
						onClick={onCancel}
						disabled={loading}
					>
						Cancel
					</Button>
					<Button
						variant='danger-soft'
						onClick={onDeletePart}
						disabled={loading}
					>
						{loading ? "Please wait..." : "Delete this part only"}
					</Button>
					<Button
						variant='danger'
						onClick={onDeleteGroup}
						disabled={loading}
					>
						{loading ? "Please wait..." : `Delete entire split (${count} parts)`}
					</Button>
				</div>
			}
		>
			<div className='flex items-start gap-4'>
				<span className='grid h-11 w-11 shrink-0 place-items-center rounded-full bg-danger/10 text-danger'>
					<AlertTriangle
						size={20}
						aria-hidden
					/>
				</span>
				<div className='space-y-3 text-sm leading-relaxed text-fg'>
					<p>
						<span className='font-semibold'>{transaction.description}</span> ({formatCurrency(Number(transaction.amount))}) is one of{" "}
						<span className='font-semibold'>{count}</span> parts of a transaction of{" "}
						<span className='font-semibold'>{formatCurrency(Number(transaction.split_total) || 0)}</span>.
					</p>
					<ul className='list-disc space-y-1 pl-5 text-muted'>
						<li>
							<span className='font-semibold text-fg'>Delete this part only</span> removes just this amount; the other {remaining}{" "}
							{remaining === 1 ? "part stays as a normal transaction" : "parts stay together as a split"}.
						</li>
						<li>
							<span className='font-semibold text-fg'>Delete entire split</span> removes all {count} parts - the whole original
							transaction.
						</li>
					</ul>
				</div>
			</div>
		</ResponsiveDialog>
	);
}
