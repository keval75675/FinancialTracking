import { useEffect, useRef, useState } from "react";
import { ArrowDownLeft, ArrowLeftRight, ArrowUpRight, Check, Copy, Repeat, Split } from "lucide-react";
import API from "../../services/api";
import { notify } from "../../utils/noty";
import SplitEditor from "./SplitEditor";
import { TransactionCloneSource, TransactionSplitModel } from "../../models/Transactions";
import { createDefaultSplits, createSplit, toSplitPayload, validateSplits } from "../../utils/transactionSplit";
import { toTransactionPayload } from "../../utils/transaction";
import { formatDate } from "../../utils/format";
import { formatDisplayDate } from "../../utils/fixedDeposit";
import { cn } from "../../lib/cn";
import { Alert, Button, Checkbox, DateInput, FormField, Input, ResponsiveDialog, SegmentedControl, Select, Switch } from "../ui";

type FormValues = Record<"txn_date" | "description" | "amount" | "type_id" | "category_id" | "subcategory_id" | "account_id", string>;

interface Props {
	open: boolean;
	onClose: () => void;
	onSaved: () => void;
	editData?: any;
	/** pre-fills a NEW transaction with the values of an existing one (clone) */
	cloneFrom?: TransactionCloneSource | null;
	/** start values of a NEW transaction (quick add: type preset, dated today) */
	initialValues?: Partial<FormValues> | null;
	types: any[];
	categories: any[];
	subCategories: any[];
	accounts: any[];
}

const EMPTY: FormValues = { txn_date: "", description: "", amount: "", type_id: "", category_id: "", subcategory_id: "", account_id: "" };

const toFormValue = (value: any) => (value === null || value === undefined ? "" : String(value));

/** types shown as a switch (more become a select) */
const MAX_TYPE_BUTTONS = 4;

/** icon of a type, guessed from its name */
const typeIcon = (name: string) => {
	const text = name.toLowerCase();
	if (text.includes("expense")) return ArrowUpRight;
	if (text.includes("income")) return ArrowDownLeft;
	if (text.includes("transfer")) return ArrowLeftRight;
	return null;
};

/** expenses are saved negative, income positive: "expense" -> -1, "income" -> 1, others keep the sign */
const signOfType = (name?: string) => {
	const text = (name || "").toLowerCase();
	if (text.includes("expense")) return -1;
	if (text.includes("income")) return 1;
	return 0;
};

/**
 * Add / edit / clone a transaction (Option D): a centred dialog on desktop, a bottom sheet on phones.
 * Type switch, big amount field, description, category / sub category, account, date, split across
 * categories and "Add another" for entering several in a row.
 */
export default function TransactionModal({
	open,
	onClose,
	onSaved,
	editData,
	cloneFrom,
	initialValues,
	types,
	categories,
	subCategories,
	accounts,
}: Props) {
	const [form, setForm] = useState<FormValues>(EMPTY);
	const [errors, setErrors] = useState<Partial<Record<keyof FormValues, string>>>({});
	const [saving, setSaving] = useState(false);
	const [addAnother, setAddAnother] = useState(false);
	const amountRef = useRef<HTMLInputElement>(null);

	// 🔥 SPLIT (new transactions, or convert the saved one into parts)
	const [splitEnabled, setSplitEnabled] = useState(false);
	const [splits, setSplits] = useState<TransactionSplitModel[]>(createDefaultSplits());

	useEffect(() => {
		setErrors({});
		// 🔥 CLONE: a new transaction with the values of an existing one, dated today
		if (cloneFrom && !editData) {
			setForm({
				txn_date: formatDate(new Date()),
				description: cloneFrom.description,
				amount: toFormValue(cloneFrom.amount),
				type_id: toFormValue(cloneFrom.type_id),
				category_id: toFormValue(cloneFrom.category_id),
				subcategory_id: toFormValue(cloneFrom.subcategory_id),
				account_id: toFormValue(cloneFrom.account_id),
			});
			// fresh keys - the parts of the copy are new rows
			setSplitEnabled(!!cloneFrom.splits);
			setSplits(cloneFrom.splits ? cloneFrom.splits.map(({ key, ...split }) => createSplit(split)) : createDefaultSplits());
			return;
		}

		// QUICK ADD: a new transaction with start values (e.g. the type), dated today
		if (initialValues && !editData) {
			setForm({ ...EMPTY, txn_date: formatDate(new Date()), ...initialValues });
			setSplitEnabled(false);
			setSplits(createDefaultSplits());
			return;
		}
		setForm({
			// a new transaction is dated today
			txn_date: editData?.txn_date || (editData ? "" : formatDate(new Date())),
			description: editData?.description || "",
			amount: editData?.amount || "",
			type_id: editData?.type_id || "",
			category_id: editData?.category_id || "",
			subcategory_id: editData?.subcategory_id || "",
			account_id: editData?.account_id || "",
		});
		setSplitEnabled(false);
		setSplits(createDefaultSplits());
	}, [editData, cloneFrom, initialValues, open]);

	const filteredCategories = form.type_id === "" ? categories : categories.filter((x: any) => x.type_id === Number(form.type_id));
	const filteredSubCategories =
		form.category_id === "" ? subCategories : subCategories.filter((x: any) => x.category_id === Number(form.category_id));
	const isNew = !editData;
	const amount = Number(form.amount) || 0;

	const handleChange = (field: keyof FormValues, value: any) => {
		setForm((prev) => ({ ...prev, [field]: value }));
		if (errors[field]) setErrors((prev) => ({ ...prev, [field]: undefined }));
	};

	const changeType = (value: string) => {
		const sign = signOfType(types.find((t: any) => String(t.id) === value)?.name);
		setForm((prev) => {
			const current = Number(prev.amount);
			// an expense entered as 500 becomes -500 (and income the other way round)
			const flip = prev.amount !== "" && current !== 0 && sign !== 0 && Math.sign(current) !== sign;
			return { ...prev, type_id: value, amount: flip ? String(-current) : prev.amount };
		});
		// part categories are filtered by type - keep the amounts, reset the categories
		setSplits((prev) => prev.map((split) => ({ ...split, category_id: "", subcategory_id: "" })));
	};

	const validate = () => {
		const next: Partial<Record<keyof FormValues, string>> = {};
		if (!form.txn_date) next.txn_date = "Pick a date.";
		if (form.amount === "" || Number.isNaN(Number(form.amount))) next.amount = "Enter the amount.";
		setErrors(next);
		return Object.keys(next).length === 0;
	};

	// 🔥 SAVE
	const handleSave = async () => {
		if (!validate()) return;
		if (splitEnabled) {
			const message = validateSplits(Number(form.amount), splits);
			if (message) {
				notify.error(message);
				return;
			}
		}

		// the parts carry the categories - one row per part
		const splitPayload = splitEnabled
			? {
					...toTransactionPayload(form),
					category_id: null,
					subcategory_id: null,
					splits: toSplitPayload(Number(form.amount), splits),
				}
			: null;

		try {
			setSaving(true);
			if (editData && splitPayload) {
				// UPDATE + convert the saved transaction into split parts
				await API.put(`/transactions/${editData.id}`, splitPayload);
			} else if (editData) {
				await API.put(`/transactions/${editData.id}`, toTransactionPayload(form));
			} else if (splitPayload) {
				// CREATE (split across categories)
				await API.post("/transactions", splitPayload);
			} else {
				await API.post("/transactions", toTransactionPayload(form));
			}

			notify.success("Saved successfully");
			onSaved();
			if (isNew && !cloneFrom && addAnother) {
				// keep date, type, account and category - clear what changes from one entry to the next
				setForm((prev) => ({ ...prev, amount: "", description: "" }));
				setSplitEnabled(false);
				setSplits(createDefaultSplits());
				amountRef.current?.focus();
			} else {
				onClose();
			}
		} catch (err) {
			console.error(err);
			notify.error("Save failed");
		} finally {
			setSaving(false);
		}
	};

	const title = editData ? "Edit Transaction" : cloneFrom ? "Clone Transaction" : "Add Transaction";
	const description = editData ? "Changes update your reports right away." : "Saved to your reports instantly.";
	const useTypeButtons = types.length > 0 && types.length <= MAX_TYPE_BUTTONS;

	return (
		<ResponsiveDialog
			open={open}
			onOpenChange={(next) => {
				if (!next) onClose();
			}}
			title={title}
			description={description}
			size='xl'
			data-testid='transaction-modal'
			footer={
				<div className='flex flex-wrap items-center justify-between gap-3'>
					{isNew && !cloneFrom ? (
						<Checkbox
							checked={addAnother}
							onCheckedChange={setAddAnother}
							label='Add another'
						/>
					) : (
						<span />
					)}
					<div className='flex flex-1 justify-end gap-2 sm:flex-none'>
						<Button
							variant='secondary'
							onClick={onClose}
							className='flex-1 sm:flex-none'
						>
							Cancel
						</Button>
						<Button
							onClick={handleSave}
							disabled={saving}
							leftIcon={
								<Check
									size={16}
									aria-hidden
								/>
							}
							className='flex-1 sm:flex-none'
						>
							Save
						</Button>
					</div>
				</div>
			}
		>
			<form
				noValidate
				onSubmit={(e) => {
					e.preventDefault();
					handleSave();
				}}
				// Enter in a text / number / date field saves (the form has no submit button of its own - the footer has it)
				onKeyDown={(e) => {
					const target = e.target as HTMLInputElement;
					if (e.key === "Enter" && target.tagName === "INPUT" && !["checkbox", "radio", "button"].includes(target.type)) {
						e.preventDefault();
						handleSave();
					}
				}}
				className='space-y-4'
			>
				{cloneFrom && !editData && (
					<Alert
						tone='info'
						icon={Copy}
						data-testid='clone-note'
					>
						Copied from "{cloneFrom.source_description}" of {formatDisplayDate(cloneFrom.source_date)}
						{cloneFrom.splits ? ` (split into ${cloneFrom.splits.length} parts)` : ""} - the date is set to today. Review and save.
					</Alert>
				)}

				{/* 🔥 RECURRING: posted automatically */}
				{editData?.recurring_transaction_id && (
					<Alert
						tone='info'
						icon={Repeat}
						data-testid='recurring-note'
					>
						Added automatically by the recurring transaction{" "}
						<span className='font-semibold'>{editData.recurring_transaction_name || ""}</span>. Changes here apply to this transaction
						only.
					</Alert>
				)}

				{/* TYPE */}
				{useTypeButtons ? (
					<SegmentedControl
						label='Type'
						fullWidth
						value={form.type_id === "" ? "" : String(form.type_id)}
						onChange={changeType}
						options={types.map((t: any) => {
							const Icon = typeIcon(t.name || "");
							return {
								value: String(t.id),
								label: t.name,
								icon: Icon ? (
									<Icon
										size={15}
										aria-hidden
									/>
								) : undefined,
							};
						})}
					/>
				) : (
					<FormField label='Type'>
						<Select
							aria-label='Type'
							value={form.type_id}
							placeholder='Select'
							options={types.map((t: any) => ({ value: t.id, label: t.name }))}
							onChange={(e) => changeType(e.target.value)}
						/>
					</FormField>
				)}

				{/* AMOUNT */}
				<div className={cn("relative rounded-2xl bg-hero px-4 py-4 text-center text-hero-fg", errors.amount && "ring-2 ring-danger")}>
					<label
						htmlFor='txn-amount'
						className='text-xs font-semibold text-hero-fg/75'
					>
						Amount
					</label>
					<div className='mt-1 flex items-center justify-center gap-1'>
						<span
							aria-hidden
							className='font-display text-2xl font-semibold text-hero-fg/70'
						>
							₹
						</span>
						<input
							ref={amountRef}
							id='txn-amount'
							type='number'
							inputMode='decimal'
							step='0.01'
							aria-label='Amount'
							aria-invalid={!!errors.amount || undefined}
							aria-describedby='txn-amount-hint'
							value={form.amount}
							onChange={(e) => handleChange("amount", e.target.value)}
							placeholder='0'
							// as wide as the number, so the ₹ sits right next to it
							style={{ width: `${Math.min(14, Math.max(2, String(form.amount).length + 1))}ch` }}
							className='num min-w-0 max-w-full bg-transparent text-center font-display text-[34px] font-semibold leading-tight text-hero-fg placeholder:text-hero-fg/40 focus:outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none'
						/>
					</div>
					<div
						id='txn-amount-hint'
						className='mt-1 text-xs text-hero-fg/70'
					>
						{errors.amount ? (
							<span className='font-semibold text-hero-neg'>{errors.amount}</span>
						) : amount < 0 ? (
							"Money out"
						) : amount > 0 ? (
							"Money in"
						) : (
							"Money out is negative, e.g. −500"
						)}
					</div>
					{amount !== 0 && (
						<button
							type='button'
							onClick={() => handleChange("amount", String(-amount))}
							className='absolute right-3 top-3 rounded-lg bg-white/10 px-2 py-1 text-xs font-semibold text-hero-fg ring-1 ring-white/20 hover:bg-white/20'
							title='Switch between money in and money out'
						>
							± Sign
						</button>
					)}
				</div>

				{/* DESCRIPTION */}
				<FormField label='Description'>
					<Input
						aria-label='Description'
						value={form.description}
						onChange={(e) => handleChange("description", e.target.value)}
						placeholder='e.g. BESCOM electricity - Nov'
					/>
				</FormField>

				{/* CATEGORY / SUB CATEGORY - or the parts of a split */}
				{!splitEnabled && (
					<div className='grid grid-cols-2 gap-3 sm:gap-4'>
						<FormField label='Category'>
							<Select
								aria-label='Category'
								value={form.category_id}
								placeholder='Select'
								options={filteredCategories.map((c: any) => ({ value: c.id, label: c.name }))}
								onChange={(e) => handleChange("category_id", e.target.value)}
							/>
						</FormField>
						<FormField label='Sub category'>
							<Select
								aria-label='SubCategory'
								value={form.subcategory_id}
								placeholder='Select'
								options={filteredSubCategories.map((s: any) => ({ value: s.id, label: s.name }))}
								onChange={(e) => handleChange("subcategory_id", e.target.value)}
							/>
						</FormField>
					</div>
				)}

				<div className='grid grid-cols-2 gap-3 sm:gap-4'>
					<FormField label='Account'>
						<Select
							aria-label='Account'
							value={form.account_id}
							placeholder='Select'
							options={accounts.map((a: any) => ({ value: a.id, label: a.name }))}
							onChange={(e) => handleChange("account_id", e.target.value)}
						/>
					</FormField>
					<FormField
						label='Date'
						error={errors.txn_date}
					>
						<DateInput
							aria-label='Date'
							value={form.txn_date}
							onChange={(e) => handleChange("txn_date", e.target.value)}
						/>
					</FormField>
				</div>

				{/* SPLIT TOGGLE */}
				<div className='rounded-xl border border-border px-3.5 py-3'>
					<Switch
						checked={splitEnabled}
						onCheckedChange={(checked) => {
							setSplitEnabled(checked);
							if (checked) {
								// the parts carry the categories
								setForm((prev) => ({ ...prev, category_id: "", subcategory_id: "" }));
							} else if (editData) {
								// back to the saved category
								setForm((prev) => ({
									...prev,
									category_id: editData.category_id || "",
									subcategory_id: editData.subcategory_id || "",
								}));
							}
						}}
						label={
							<span className='flex items-center gap-2'>
								<Split
									size={15}
									aria-hidden
									className='text-primary'
								/>
								{editData
									? "Split this transaction across multiple categories / sub categories"
									: "Split across multiple categories / sub categories"}
							</span>
						}
						description={editData?.split_group_id ? "(already a part of a split - it will be split further)" : undefined}
					/>
				</div>

				{splitEnabled && (
					<SplitEditor
						totalAmount={form.amount === "" ? "" : Number(form.amount)}
						typeId={form.type_id === "" ? "" : Number(form.type_id)}
						categories={categories}
						subCategories={subCategories}
						splits={splits}
						onChange={setSplits}
					/>
				)}
			</form>
		</ResponsiveDialog>
	);
}
