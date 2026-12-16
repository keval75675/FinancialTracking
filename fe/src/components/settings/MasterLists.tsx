import { ReactNode } from "react";
import { EyeOff, Layers, ListTree, Lock, Pencil, Plus, Trash2 } from "lucide-react";
import { CategoryModel } from "../../models/category";
import { SubCategoryModel } from "../../models/subcategory";
import { TypeModel } from "../../models/type";
import { categoryVisual } from "../../lib/categoryVisual";
import { Badge } from "../ui/Badge";
import { CategoryIcon } from "../ui/CategoryIcon";
import { ActionMenu } from "../ui/DropdownMenu";

/** "1 category" / "3 categories" */
export const countOf = (count: number, one: string, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

/** The white list card the three lists share: one row per item, divided by hairlines. */
export function MasterList({ label, children, testId }: { label: string; children: ReactNode; testId?: string }) {
	return (
		<ul
			aria-label={label}
			data-testid={testId}
			className='divide-y divide-border overflow-hidden rounded-card border border-border bg-surface shadow-card'
		>
			{children}
		</ul>
	);
}

interface RowProps {
	icon: ReactNode;
	title: ReactNode;
	meta?: ReactNode;
	extra?: ReactNode;
	actions?: ReactNode;
	testId?: string;
}

/** One row: icon, title, one muted line, optional extra (badges) and the "⋯" menu. */
export function MasterRow({ icon, title, meta, extra, actions, testId }: RowProps) {
	return (
		<li
			className='flex items-center gap-3 px-4 py-3 md:px-5'
			data-testid={testId}
		>
			{icon}
			<div className='min-w-0 flex-1'>
				<div className='truncate font-semibold text-fg'>{title}</div>
				{meta && <div className='truncate text-[13px] text-muted'>{meta}</div>}
			</div>
			{extra}
			{actions}
		</li>
	);
}

interface CategoryRowProps {
	category: CategoryModel;
	subCount: number;
	onShowSubs: (category: CategoryModel) => void;
	onAddSub: (category: CategoryModel) => void;
	onEdit: (category: CategoryModel) => void;
	onDelete: (category: CategoryModel) => void;
}

export function CategoryRow({ category, subCount, onShowSubs, onAddSub, onEdit, onDelete }: CategoryRowProps) {
	const visual = categoryVisual(category.name);
	return (
		<MasterRow
			icon={
				<CategoryIcon
					icon={visual.icon}
					tone={visual.tone}
				/>
			}
			title={category.name}
			meta={`${category.type_name || "No type"} · ${countOf(subCount, "sub category", "sub categories")}`}
			extra={
				!category.include_in_reports && (
					<span
						className='text-subtle'
						title='Not included in reports'
					>
						<EyeOff
							size={17}
							aria-hidden
						/>
						<span className='sr-only'>Not included in reports</span>
					</span>
				)
			}
			actions={
				<ActionMenu
					label={`Actions for ${category.name}`}
					items={[
						{
							label: "Sub categories",
							ariaLabel: `Sub categories of ${category.name}`,
							icon: ListTree,
							onSelect: () => onShowSubs(category),
						},
						{
							label: "Add sub category",
							ariaLabel: `Add sub category to ${category.name}`,
							icon: Plus,
							onSelect: () => onAddSub(category),
						},
						{ label: "Edit", ariaLabel: `Edit ${category.name}`, icon: Pencil, separatorBefore: true, onSelect: () => onEdit(category) },
						{ label: "Delete", ariaLabel: `Delete ${category.name}`, icon: Trash2, danger: true, onSelect: () => onDelete(category) },
					]}
				/>
			}
		/>
	);
}

interface SubCategoryRowProps {
	subcategory: SubCategoryModel;
	onEdit: (subcategory: SubCategoryModel) => void;
	onDelete: (subcategory: SubCategoryModel) => void;
}

export const splitKeywords = (keywords?: string | null) =>
	(keywords || "")
		.split(",")
		.map((k) => k.trim())
		.filter(Boolean);

export function SubCategoryRow({ subcategory, onEdit, onDelete }: SubCategoryRowProps) {
	const visual = categoryVisual(subcategory.category_name);
	const keywords = splitKeywords(subcategory.keywords);
	const shown = keywords.slice(0, 4);
	return (
		<MasterRow
			icon={
				<CategoryIcon
					icon={visual.icon}
					tone={visual.tone}
					size='sm'
				/>
			}
			title={subcategory.name}
			meta={
				<>
					{subcategory.category_name}
					{keywords.length > 0 && (
						<span className='md:hidden'>
							{" · "}
							{countOf(keywords.length, "keyword")}
						</span>
					)}
				</>
			}
			extra={
				keywords.length > 0 && (
					<div
						className='hidden max-w-[45%] flex-wrap justify-end gap-1 md:flex'
						aria-label='Keywords'
					>
						{shown.map((k) => (
							<Badge
								key={k}
								className='font-medium'
							>
								{k}
							</Badge>
						))}
						{keywords.length > shown.length && <Badge className='font-medium'>+{keywords.length - shown.length}</Badge>}
					</div>
				)
			}
			actions={
				<ActionMenu
					label={`Actions for ${subcategory.name}`}
					items={[
						{ label: "Edit", ariaLabel: `Edit ${subcategory.name}`, icon: Pencil, onSelect: () => onEdit(subcategory) },
						{
							label: "Delete",
							ariaLabel: `Delete ${subcategory.name}`,
							icon: Trash2,
							danger: true,
							separatorBefore: true,
							onSelect: () => onDelete(subcategory),
						},
					]}
				/>
			}
		/>
	);
}

interface TypeRowProps {
	type: TypeModel;
	categoryCount: number;
	onEdit: (type: TypeModel) => void;
	onDelete: (type: TypeModel) => void;
}

export function TypeRow({ type, categoryCount, onEdit, onDelete }: TypeRowProps) {
	return (
		<MasterRow
			icon={
				<CategoryIcon
					icon={Layers}
					tone={type.is_system ? "neutral" : "primary"}
				/>
			}
			title={type.name}
			meta={countOf(categoryCount, "category", "categories")}
			extra={
				type.is_system && (
					<Badge
						icon={
							<Lock
								size={11}
								aria-hidden
							/>
						}
						title='Built in - cannot be changed'
					>
						System
					</Badge>
				)
			}
			actions={
				type.is_system ? (
					<span
						className='w-10'
						aria-hidden
					/>
				) : (
					<ActionMenu
						label={`Actions for ${type.name}`}
						items={[
							{ label: "Edit", ariaLabel: `Edit ${type.name}`, icon: Pencil, onSelect: () => onEdit(type) },
							{
								label: "Delete",
								ariaLabel: `Delete ${type.name}`,
								icon: Trash2,
								danger: true,
								separatorBefore: true,
								onSelect: () => onDelete(type),
							},
						]}
					/>
				)
			}
		/>
	);
}
