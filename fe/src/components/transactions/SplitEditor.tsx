import { Plus, Trash2 } from "lucide-react";
import { TransactionSplitModel } from "../../models/Transactions";
import { formatCurrency } from "../../utils/format";
import { cn } from "../../lib/cn";
import { MIN_SPLIT_PARTS, assignRemaining, createSplit, distributeEvenly, getSplitAllocated, getSplitRemaining } from "../../utils/transactionSplit";
import { Button } from "../ui/Button";
import { Input } from "../ui/Input";
import { Select } from "../ui/Select";

interface Props {
	/** Signed amount of the parent transaction (negative = expense). */
	totalAmount: number | "";
	/** When set, only categories of this type are offered. */
	typeId?: number | "";
	categories: any[];
	subCategories: any[];
	splits: TransactionSplitModel[];
	onChange: (splits: TransactionSplitModel[]) => void;
}

const small = "h-10 text-sm md:h-9";

/**
 * Editable list of split parts (amount / category / sub category / note)
 * with a running "allocated vs remaining" summary. Used by the add
 * transaction form and by the split modal of the bulk / import grids.
 */
export default function SplitEditor({ totalAmount, typeId, categories, subCategories, splits, onChange }: Props) {
	const total = Math.abs(Number(totalAmount) || 0);
	const allocated = getSplitAllocated(splits);
	const remaining = getSplitRemaining(totalAmount, splits);
	const hasTotal = total > 0;

	const filteredCategories = typeId === "" || typeId === undefined ? categories : categories.filter((c: any) => c.type_id === Number(typeId));

	const updateSplit = (key: string, field: keyof TransactionSplitModel, value: any) => {
		onChange(
			splits.map((split) => {
				if (split.key !== key) return split;
				const updated = { ...split, [field]: value };
				if (field === "category_id") {
					updated.subcategory_id = ""; // reset subcategory when category changes
				}
				return updated;
			}),
		);
	};

	const addSplit = () => onChange([...splits, createSplit()]);

	const removeSplit = (key: string) => {
		if (splits.length <= MIN_SPLIT_PARTS) return;
		onChange(splits.filter((split) => split.key !== key));
	};

	const remainingClass = remaining === 0 ? "text-success" : remaining < 0 ? "text-danger" : "text-warning";
	const allocatedShare = hasTotal ? Math.min(100, (allocated / total) * 100) : 0;

	return (
		<div
			className='space-y-3 rounded-2xl border border-border bg-surface-2/60 p-3 md:p-4'
			data-testid='split-editor'
		>
			{/* HEADER */}
			<div className='flex flex-wrap items-center justify-between gap-2'>
				<div className='text-sm'>
					<span className='text-muted'>Amount to split: </span>
					<span
						className='num font-semibold text-fg'
						data-testid='split-total'
					>
						{formatCurrency(total)}
					</span>
				</div>

				<div className='flex gap-2'>
					<Button
						variant='secondary'
						size='sm'
						onClick={() => onChange(distributeEvenly(totalAmount, splits))}
						disabled={!hasTotal}
					>
						Split evenly
					</Button>
					<Button
						variant='soft'
						size='sm'
						onClick={addSplit}
						leftIcon={
							<Plus
								size={14}
								aria-hidden
							/>
						}
					>
						Add part
					</Button>
				</div>
			</div>

			{!hasTotal && (
				<p className='text-xs font-medium text-warning'>Enter the transaction amount first, then allocate it across the parts below.</p>
			)}

			{/* PARTS */}
			<div className='space-y-2'>
				{splits.map((split, index) => {
					const filteredSubCategories =
						split.category_id === "" ? [] : subCategories.filter((s: any) => s.category_id === Number(split.category_id));

					return (
						<div
							key={split.key}
							className='grid grid-cols-12 items-center gap-2 rounded-xl border border-border bg-surface p-2'
							data-testid={`split-row-${index}`}
						>
							<div className='num col-span-12 text-xs font-semibold text-muted sm:col-span-1'>#{index + 1}</div>

							<div className='col-span-6 sm:col-span-2'>
								<Input
									type='number'
									min='0'
									step='0.01'
									inputMode='decimal'
									aria-label={`Split ${index + 1} amount`}
									placeholder='Amount'
									value={split.amount}
									onChange={(e) => updateSplit(split.key, "amount", e.target.value === "" ? "" : Number(e.target.value))}
									inputClassName={cn(small, "px-2.5")}
								/>
							</div>

							<div className='col-span-6 sm:col-span-3'>
								<Select
									aria-label={`Split ${index + 1} category`}
									value={split.category_id}
									onChange={(e) => updateSplit(split.key, "category_id", e.target.value === "" ? "" : Number(e.target.value))}
									placeholder='Category'
									options={filteredCategories.map((c: any) => ({ value: c.id, label: c.name }))}
									selectClassName={cn(small, "pl-2.5 pr-8")}
								/>
							</div>

							<div className='col-span-6 sm:col-span-3'>
								<Select
									aria-label={`Split ${index + 1} sub category`}
									value={split.subcategory_id}
									onChange={(e) => updateSplit(split.key, "subcategory_id", e.target.value === "" ? "" : Number(e.target.value))}
									disabled={split.category_id === ""}
									placeholder='Sub category'
									options={filteredSubCategories.map((s: any) => ({ value: s.id, label: s.name }))}
									selectClassName={cn(small, "pl-2.5 pr-8")}
								/>
							</div>

							<div className='col-span-4 sm:col-span-2'>
								<Input
									type='text'
									aria-label={`Split ${index + 1} note`}
									placeholder='Note'
									value={split.description}
									onChange={(e) => updateSplit(split.key, "description", e.target.value)}
									inputClassName={cn(small, "px-2.5")}
								/>
							</div>

							<div className='col-span-2 flex items-center justify-end gap-0.5 sm:col-span-1'>
								{hasTotal && remaining !== 0 && (
									<button
										type='button'
										onClick={() => onChange(assignRemaining(totalAmount, splits, split.key))}
										title='Assign the remaining amount to this part'
										aria-label={`Assign remaining to split ${index + 1}`}
										className='rounded-md px-1.5 py-1 text-xs font-semibold text-primary hover:bg-primary/10'
									>
										Fill
									</button>
								)}
								<button
									type='button'
									onClick={() => removeSplit(split.key)}
									disabled={splits.length <= MIN_SPLIT_PARTS}
									aria-label={`Remove split ${index + 1}`}
									className='grid h-8 w-8 place-items-center rounded-lg text-danger hover:bg-danger/10 disabled:opacity-30'
								>
									<Trash2 size={15} />
								</button>
							</div>
						</div>
					);
				})}
			</div>

			{/* SUMMARY */}
			<div
				className='space-y-2 border-t border-border pt-3 text-sm'
				data-testid='split-summary'
			>
				<div className='flex flex-wrap justify-between gap-2'>
					<div>
						<span className='text-muted'>Allocated: </span>
						<span className='num font-semibold text-fg'>{formatCurrency(allocated)}</span>
					</div>
					<div className={cn("num font-semibold", remainingClass)}>
						{remaining === 0 && hasTotal && "Fully allocated"}
						{remaining > 0 && `Remaining: ${formatCurrency(remaining)}`}
						{remaining < 0 && `Over allocated by ${formatCurrency(Math.abs(remaining))}`}
					</div>
				</div>
				{hasTotal && (
					<div
						aria-hidden
						className='h-1.5 overflow-hidden rounded-full bg-border'
					>
						<div
							className={cn(
								"h-full rounded-full transition-[width]",
								remaining < 0 ? "bg-danger" : remaining === 0 ? "bg-success" : "bg-primary",
							)}
							style={{ width: `${allocatedShare}%` }}
						/>
					</div>
				)}
			</div>
		</div>
	);
}
