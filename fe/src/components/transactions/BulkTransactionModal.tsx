import { useEffect, useState } from "react";
import { Plus, Split, Trash2 } from "lucide-react";
import API from "../../services/api";
import { notify } from "../../utils/noty";
import SplitBadge from "./SplitBadge";
import SplitTransactionModal from "./SplitTransactionModal";
import { TransactionSplitModel } from "../../models/Transactions";
import { describeSplits, isSplitValid, toSplitPayload, validateSplits } from "../../utils/transactionSplit";
import { Button, DateInput, IconButton, Input, Money, ResponsiveDialog, Select } from "../ui";

interface LookupItem {
	id: number;
	name: string;
}

interface TransactionRow {
	id: string;
	txn_date: string;
	description: string;
	amount: number | "";
	type_id: number | "";
	category_id: number | "";
	subcategory_id: number | "";
	account_id: number | "";
	/** when set the row is saved as one transaction per part */
	splits?: TransactionSplitModel[];
}

interface Props {
	open: boolean;
	onClose: () => void;
	onSaved: () => void;
}

export default function BulkTransactionModal({ open, onClose, onSaved }: Props) {
	const [saving, setSaving] = useState(false);
	const [types, setTypes] = useState<LookupItem[]>([]);
	const [categories, setCategories] = useState<any[]>([]);
	const [subcategories, setSubcategories] = useState<any[]>([]);
	const [accounts, setAccounts] = useState<LookupItem[]>([]);

	const createRow = (): TransactionRow => ({
		id: crypto.randomUUID(),
		txn_date: new Date().toLocaleDateString("en-CA"),
		description: "",
		amount: "",
		type_id: "",
		category_id: "",
		subcategory_id: "",
		account_id: "",
	});

	const [rows, setRows] = useState<TransactionRow[]>([createRow()]);
	const [splitRowId, setSplitRowId] = useState<string | null>(null);
	const splitRow = rows.find((x) => x.id === splitRowId) || null;

	useEffect(() => {
		if (open) {
			loadMasters();
		}
	}, [open]);

	const loadMasters = async () => {
		const [typeRes, categoryRes, subCategoryRes, accountRes] = await Promise.all([
			API.get("/master/types"),
			API.get("/master/categories"),
			API.get("/master/subcategories"),
			API.get("/master/accounts"),
		]);

		setTypes(typeRes.data);
		setCategories(categoryRes.data);
		setSubcategories(subCategoryRes.data);
		setAccounts(accountRes.data);
	};

	const updateRow = (rowId: string, field: string, value: any) => {
		setRows((prev) =>
			prev.map((row) => {
				if (row.id !== rowId) return row;
				const updated = {
					...row,
					[field]: value,
				};

				// Reset category/subcategory
				if (field === "type_id") {
					updated.category_id = "";
					updated.subcategory_id = "";
					// the parts were picked from the categories of the old type
					delete updated.splits;
				}

				if (field === "category_id") {
					updated.subcategory_id = "";
				}

				return updated;
			}),
		);
	};

	const addRow = () => {
		setRows([...rows, createRow()]);
	};

	const deleteRow = (rowId: string) => {
		setRows(rows.filter((x) => x.id !== rowId));
	};

	const applySplit = (splits: TransactionSplitModel[]) => {
		if (!splitRowId) return;
		setRows((prev) => prev.map((row) => (row.id === splitRowId ? { ...row, splits, category_id: "", subcategory_id: "" } : row)));
		setSplitRowId(null);
	};

	const removeSplit = () => {
		if (!splitRowId) return;
		setRows((prev) =>
			prev.map((row) => {
				if (row.id !== splitRowId) return row;
				const { splits, ...rest } = row;
				return rest;
			}),
		);
		setSplitRowId(null);
	};

	const saveAll = async () => {
		const invalidRows = rows.filter((x) => !x.description || !x.amount || !x.account_id || (!x.splits && !x.category_id));

		if (invalidRows.length > 0) {
			notify.error("Please fill all required fields");
			return;
		}

		const invalidSplitIndex = rows.findIndex((x) => x.splits && validateSplits(Number(x.amount), x.splits) !== null);
		if (invalidSplitIndex >= 0) {
			notify.error(`Row ${invalidSplitIndex + 1}: ${validateSplits(Number(rows[invalidSplitIndex].amount), rows[invalidSplitIndex].splits!)}`);
			return;
		}

		try {
			setSaving(true);
			const payload = rows.map((x) => ({
				txn_date: new Date(x.txn_date).toLocaleDateString("en-CA"),
				description: x.description,
				amount: Number(x.amount),
				type_id: x.type_id,
				category_id: x.splits ? null : x.category_id,
				subcategory_id: x.splits ? null : x.subcategory_id || null,
				account_id: x.account_id,
				...(x.splits ? { splits: toSplitPayload(Number(x.amount), x.splits) } : {}),
			}));
			//console.log(payload);
			await API.post("/transactions/save", {
				data: payload,
			});

			notify.success(`${rows.length} transactions added`);
			onSaved();
			onClose();
			setRows([createRow()]);
		} catch {
			notify.error("Failed to save transactions");
		} finally {
			setSaving(false);
		}
	};

	const total = rows.reduce((sum, row) => sum + (Number(row.amount) || 0), 0);
	const field = "h-10 text-sm md:h-9";
	const selectField = `${field} pl-2.5 pr-8`;
	/** visible label on phones (the inputs carry their own aria-label) */
	const phoneLabel = (text: string) => (
		<span
			aria-hidden
			className='mb-1 block text-[11px] font-semibold text-muted md:hidden'
		>
			{text}
		</span>
	);

	return (
		<ResponsiveDialog
			open={open}
			onOpenChange={(next) => {
				if (!next) onClose();
			}}
			title='Bulk Add Transactions'
			description='Type several transactions in one go - each row is saved as a transaction.'
			size='full'
			className='md:h-[85vh]'
			footer={
				<div className='flex flex-wrap items-center justify-between gap-3'>
					<div className='num text-sm text-muted'>
						{rows.length} {rows.length === 1 ? "row" : "rows"} · total{" "}
						<Money
							value={total}
							sign='always'
							className='font-semibold text-fg'
						/>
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
							onClick={saveAll}
							disabled={saving}
							className='flex-1 sm:flex-none'
						>
							{saving ? "Saving..." : "Save All"}
						</Button>
					</div>
				</div>
			}
		>
			<div className='space-y-3'>
				{/* column titles (desktop) */}
				<div
					aria-hidden
					className='hidden gap-2 px-3 text-xs font-semibold text-muted md:grid md:grid-cols-[140px_minmax(160px,2fr)_120px_130px_minmax(130px,1fr)_minmax(130px,1fr)_minmax(130px,1fr)_76px]'
				>
					<span>Date</span>
					<span>Description</span>
					<span>Amount</span>
					<span>Type</span>
					<span>Category</span>
					<span>Sub category</span>
					<span>Account</span>
					<span className='text-right'>Actions</span>
				</div>

				<ul className='space-y-2'>
					{rows.map((row, index) => {
						const filteredCategories = categories.filter((c) => c.type_id === row.type_id);
						const filteredSubCategories = subcategories.filter((s) => s.category_id === row.category_id);

						return (
							<li
								key={row.id}
								data-testid='bulk-row'
								className='grid grid-cols-2 gap-2 rounded-2xl border border-border bg-surface p-3 md:grid-cols-[140px_minmax(160px,2fr)_120px_130px_minmax(130px,1fr)_minmax(130px,1fr)_minmax(130px,1fr)_76px] md:items-center md:rounded-xl md:p-2'
							>
								<div className='col-span-2 flex items-center justify-between md:hidden'>
									<span className='num text-xs font-bold text-muted'>Row {index + 1}</span>
								</div>
								<label className='min-w-0'>
									{phoneLabel("Date")}
									<DateInput
										aria-label='Date'
										value={row.txn_date}
										onChange={(e) => updateRow(row.id, "txn_date", e.target.value)}
										inputClassName={`${field} px-2.5`}
									/>
								</label>
								<label className='col-span-2 min-w-0 md:col-span-1'>
									{phoneLabel("Description")}
									<Input
										aria-label='Description'
										value={row.description}
										onChange={(e) => updateRow(row.id, "description", e.target.value)}
										inputClassName={`${field} px-2.5`}
									/>
								</label>
								<label className='min-w-0'>
									{phoneLabel("Amount")}
									<Input
										type='number'
										inputMode='decimal'
										aria-label='Amount'
										value={row.amount}
										onChange={(e) => updateRow(row.id, "amount", e.target.value)}
										inputClassName={`${field} px-2.5`}
									/>
								</label>
								<label className='min-w-0'>
									{phoneLabel("Type")}
									<Select
										aria-label='Type'
										value={row.type_id}
										onChange={(e) => updateRow(row.id, "type_id", Number(e.target.value))}
										placeholder='Select'
										options={types.map((x) => ({ value: x.id, label: x.name }))}
										selectClassName={selectField}
									/>
								</label>

								{row.splits ? (
									<div className='col-span-2 flex items-center md:justify-center'>
										<SplitBadge
											count={row.splits.length}
											invalid={!isSplitValid(Number(row.amount), row.splits)}
											title={describeSplits(row.splits, categories, subcategories)}
											onClick={() => setSplitRowId(row.id)}
										/>
									</div>
								) : (
									<>
										<label className='min-w-0'>
											{phoneLabel("Category")}
											<Select
												aria-label='Category'
												value={row.category_id}
												onChange={(e) => updateRow(row.id, "category_id", Number(e.target.value))}
												placeholder='Select'
												options={filteredCategories.map((x) => ({ value: x.id, label: x.name }))}
												selectClassName={selectField}
											/>
										</label>
										<label className='min-w-0'>
											{phoneLabel("Sub category")}
											<Select
												aria-label='Sub Category'
												value={row.subcategory_id}
												onChange={(e) => updateRow(row.id, "subcategory_id", Number(e.target.value))}
												placeholder='Select'
												options={filteredSubCategories.map((x) => ({ value: x.id, label: x.name }))}
												selectClassName={selectField}
											/>
										</label>
									</>
								)}

								<label className='min-w-0'>
									{phoneLabel("Account")}
									<Select
										aria-label='Account'
										value={row.account_id}
										onChange={(e) => updateRow(row.id, "account_id", Number(e.target.value))}
										placeholder='Select'
										options={accounts.map((x) => ({ value: x.id, label: x.name }))}
										selectClassName={selectField}
									/>
								</label>

								<div className='flex items-end justify-end gap-1 md:items-center'>
									<IconButton
										icon={Split}
										label={row.splits ? "Edit Split" : "Split"}
										title={row.splits ? "Edit split" : row.amount ? "Split across categories" : "Enter an amount to split"}
										onClick={() => setSplitRowId(row.id)}
										disabled={!row.amount}
										size='sm'
										variant={row.splits ? "soft" : "ghost"}
									/>
									<IconButton
										icon={Trash2}
										label='Delete'
										title='Delete row'
										onClick={() => deleteRow(row.id)}
										size='sm'
										variant='danger'
									/>
								</div>
							</li>
						);
					})}
				</ul>

				<Button
					variant='soft'
					onClick={addRow}
					leftIcon={
						<Plus
							size={16}
							aria-hidden
						/>
					}
				>
					Add Row
				</Button>
			</div>

			{/* Split */}
			<SplitTransactionModal
				open={!!splitRow}
				transaction={splitRow ? { ...splitRow, amount: Number(splitRow.amount) } : null}
				splits={splitRow?.splits}
				categories={categories}
				subCategories={subcategories}
				onClose={() => setSplitRowId(null)}
				onApply={applySplit}
				onRemove={removeSplit}
			/>
		</ResponsiveDialog>
	);
}
