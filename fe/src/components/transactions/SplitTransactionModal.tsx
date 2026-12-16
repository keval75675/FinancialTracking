import { useEffect, useState } from "react";
import { Alert, Button, ResponsiveDialog } from "../ui";
import { formatDate as formatDay } from "../../lib/format";
import SplitEditor from "./SplitEditor";
import { TransactionSplitModel } from "../../models/Transactions";
import { formatCurrency } from "../../utils/format";
import { createDefaultSplits, validateSplits } from "../../utils/transactionSplit";

export interface SplitTarget {
	txn_date?: string;
	description?: string;
	amount: number | "";
	type_id?: number | "";
}

interface Props {
	open: boolean;
	/** The row being split (date / description / amount are shown read-only). */
	transaction: SplitTarget | null;
	/** Existing split of the row, if any. */
	splits?: TransactionSplitModel[] | null;
	categories: any[];
	subCategories: any[];
	onClose: () => void;
	onApply: (splits: TransactionSplitModel[]) => void;
	/** Called when the user removes an existing split from the row. */
	onRemove?: () => void;
}

/**
 * Modal used by the bulk add grid and the import preview to split a single
 * row into several categories / sub categories.
 */
export default function SplitTransactionModal({ open, transaction, splits, categories, subCategories, onClose, onApply, onRemove }: Props) {
	const [draft, setDraft] = useState<TransactionSplitModel[]>(createDefaultSplits());
	const [error, setError] = useState("");

	useEffect(() => {
		if (!open) return;
		setDraft(splits && splits.length > 0 ? splits : createDefaultSplits());
		setError("");
	}, [open, splits]);

	if (!open || !transaction) return null;

	const handleApply = () => {
		const message = validateSplits(transaction.amount, draft);
		if (message) {
			setError(message);
			return;
		}
		onApply(draft);
	};

	const hasExistingSplit = !!splits && splits.length > 0;

	return (
		<ResponsiveDialog
			open={open}
			onOpenChange={(next) => {
				if (!next) onClose();
			}}
			title='Split Transaction'
			description='Share the amount across categories - the parts must add up to the total.'
			size='3xl'
			footer={
				<div className='flex flex-wrap items-center justify-between gap-2'>
					<div>
						{hasExistingSplit && onRemove && (
							<Button
								variant='ghost'
								onClick={onRemove}
								className='text-danger hover:bg-danger/10 hover:text-danger'
							>
								Remove split
							</Button>
						)}
					</div>
					<div className='flex flex-1 justify-end gap-2 sm:flex-none'>
						<Button
							variant='secondary'
							onClick={onClose}
							className='flex-1 sm:flex-none'
						>
							Cancel
						</Button>
						<Button
							onClick={handleApply}
							className='flex-1 sm:flex-none'
						>
							Apply split
						</Button>
					</div>
				</div>
			}
		>
			<div
				className='space-y-4'
				data-testid='split-transaction-modal'
			>
				{/* SUMMARY OF THE ROW */}
				<div className='grid grid-cols-3 gap-4 rounded-2xl border border-border bg-surface-2/60 p-4 text-sm'>
					<div className='min-w-0'>
						<div className='text-xs text-muted'>Date</div>
						<div
							className='num mt-1 font-semibold text-fg'
							title={transaction.txn_date ? formatDay(transaction.txn_date) : undefined}
						>
							{transaction.txn_date || "-"}
						</div>
					</div>
					<div className='min-w-0'>
						<div className='text-xs text-muted'>Description</div>
						<div
							className='mt-1 truncate font-semibold text-fg'
							title={transaction.description}
						>
							{transaction.description || "-"}
						</div>
					</div>
					<div className='min-w-0'>
						<div className='text-xs text-muted'>Amount</div>
						<div className={`num mt-1 font-semibold ${Number(transaction.amount) < 0 ? "text-danger" : "text-success"}`}>
							{formatCurrency(Number(transaction.amount) || 0)}
						</div>
					</div>
				</div>

				<SplitEditor
					totalAmount={transaction.amount}
					typeId={transaction.type_id}
					categories={categories}
					subCategories={subCategories}
					splits={draft}
					onChange={(next) => {
						setDraft(next);
						setError("");
					}}
				/>

				{error && (
					<Alert
						tone='danger'
						role='alert'
					>
						{error}
					</Alert>
				)}
			</div>
		</ResponsiveDialog>
	);
}
