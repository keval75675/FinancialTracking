import { ReactNode, useMemo, useState } from "react";
import {
	ArrowDownLeft,
	ArrowLeftRight,
	ArrowUpRight,
	Bell,
	Briefcase,
	Car,
	ChartColumn,
	CircleHelp,
	Copy,
	Download,
	House,
	Landmark,
	Moon,
	Pencil,
	PiggyBank,
	Plus,
	Scale,
	Search,
	ShoppingBag,
	Split,
	Sun,
	Tag,
	Target,
	Trash2,
	Upload,
	Utensils,
	Wallet,
	Zap,
} from "lucide-react";
import {
	ActionMenu,
	Alert,
	Avatar,
	Badge,
	Button,
	Card,
	CardHeader,
	CategoryIcon,
	Checkbox,
	Combobox,
	ConfirmDialog,
	DataTableColumn,
	DateInput,
	DateRangePicker,
	Delta,
	EmptyState,
	ErrorState,
	FilterBar,
	FilterChip,
	FormField,
	IconButton,
	InlineEdit,
	Input,
	Money,
	Pagination,
	Popover,
	PopoverContent,
	PopoverTrigger,
	Progress,
	ProgressRing,
	ResponsiveDialog,
	ResponsiveList,
	SearchInput,
	SegmentedControl,
	Select,
	SelectionBar,
	Sheet,
	Skeleton,
	SkeletonCard,
	StatCard,
	Switch,
	Tabs,
	TabsContent,
	TabsList,
	TabsTrigger,
	Textarea,
	Tooltip,
	usageTone,
} from "../../components/ui";
import {
	AccountCard,
	AccountCarousel,
	HeroBand,
	HeroStat,
	MobileHero,
	MonthSwitcher,
	OverlapContent,
	PalettePicker,
	QuickActions,
} from "../../components/hero";
import { useTheme } from "../../theme";
import { DateRangeValue, rangeForPeriod } from "../../lib/dateRanges";
import { formatRelativeDay } from "../../lib/format";
import { budgetItemStatus, fixedDepositStatus, recurringStatus, statusStyle } from "../../constants/statusTones";
import { notify } from "../../utils/noty";
import type { AnyTone } from "../../components/ui/tone";

/**
 * /__kit - development-only showcase of the design system (Option D). Every component in the
 * current palette; switch palette / mode / density at the top. Not routed in production builds.
 */

interface DemoTxn {
	id: number;
	date: string;
	description: string;
	category: string;
	tone: AnyTone;
	icon: typeof House;
	account: string;
	amount: number;
	badge?: string;
}

const today = new Date();
const daysAgo = (n: number) => {
	const d = new Date(today);
	d.setDate(d.getDate() - n);
	return d.toISOString().slice(0, 10);
};

const TXNS: DemoTxn[] = [
	{
		id: 1,
		date: daysAgo(0),
		description: "Salary credit · ACME Corp",
		category: "Salary",
		tone: "success",
		icon: Briefcase,
		account: "HDFC Savings",
		amount: 185000,
	},
	{
		id: 2,
		date: daysAgo(0),
		description: "Swiggy · Dinner",
		category: "Food & Dining",
		tone: "chart-2",
		icon: Utensils,
		account: "HDFC Credit",
		amount: -640,
	},
	{
		id: 3,
		date: daysAgo(1),
		description: "Monthly rent",
		category: "Housing",
		tone: "primary",
		icon: House,
		account: "ICICI Salary",
		amount: -28500,
		badge: "Recurring",
	},
	{
		id: 4,
		date: daysAgo(2),
		description: "Amazon · Headphones + cable",
		category: "Shopping",
		tone: "chart-4",
		icon: ShoppingBag,
		account: "HDFC Credit",
		amount: -4052,
		badge: "Split · 2",
	},
	{
		id: 5,
		date: daysAgo(4),
		description: "BESCOM electricity",
		category: "Utilities",
		tone: "chart-3",
		icon: Zap,
		account: "ICICI Salary",
		amount: -2310,
	},
	{
		id: 6,
		date: daysAgo(4),
		description: "UPI · 9876xxxx21",
		category: "",
		tone: "warning",
		icon: CircleHelp,
		account: "HDFC Savings",
		amount: -1200,
	},
	{ id: 7, date: daysAgo(5), description: "Uber · Airport", category: "Travel", tone: "chart-5", icon: Car, account: "HDFC Credit", amount: -860 },
];

const CATEGORY_OPTIONS = [
	"Food & Dining",
	"Housing",
	"Travel",
	"Shopping",
	"Utilities",
	"Salary",
	"Investments",
	"Health",
	"Education",
	"Entertainment",
].map((c, i) => ({
	value: String(i + 1),
	label: c,
}));

function Section({ id, title, description, children }: { id: string; title: string; description?: string; children: ReactNode }) {
	return (
		<section
			id={id}
			aria-labelledby={`${id}-title`}
			className='scroll-mt-6'
		>
			<div className='mb-4'>
				<h2
					id={`${id}-title`}
					className='font-display text-xl font-semibold text-fg'
				>
					{title}
				</h2>
				{description && <p className='mt-1 text-sm text-muted'>{description}</p>}
			</div>
			{children}
		</section>
	);
}

function Label({ children }: { children: ReactNode }) {
	return <div className='mb-2 text-[11px] font-bold uppercase tracking-wider text-subtle'>{children}</div>;
}

const TOKENS = [
	"bg",
	"surface",
	"surface-2",
	"border",
	"fg",
	"muted",
	"subtle",
	"primary",
	"success",
	"danger",
	"warning",
	"info",
	"chart-1",
	"chart-2",
	"chart-3",
	"chart-4",
	"chart-5",
	"chart-6",
	"hero-a",
	"hero-b",
	"hero-c",
];

export default function KitPage() {
	const { prefs, setPrefs, setPalette, resolvedMode, setMode } = useTheme();
	const [range, setRange] = useState<DateRangeValue>({ period: "currentMonth", ...rangeForPeriod("currentMonth") });
	const [status, setStatus] = useState<"ACTIVE" | "ARCHIVED" | "ALL">("ACTIVE");
	const [category, setCategory] = useState("1");
	const [search, setSearch] = useState("");
	const [selected, setSelected] = useState<(string | number)[]>([]);
	const [page, setPage] = useState(1);
	const [pageSize, setPageSize] = useState(20);
	const [dialog, setDialog] = useState(false);
	const [confirm, setConfirm] = useState(false);
	const [sheet, setSheet] = useState(false);
	const [month, setMonth] = useState(today.toISOString().slice(0, 7) + "-01");
	const [agree, setAgree] = useState(true);
	const [notifyOn, setNotifyOn] = useState(false);
	const [description, setDescription] = useState("Swiggy · Dinner");
	const [accountFilter, setAccountFilter] = useState("HDFC Savings");

	const rows = useMemo(() => TXNS.filter((t) => !search || t.description.toLowerCase().includes(search.toLowerCase())), [search]);

	const columns: DataTableColumn<DemoTxn>[] = [
		{
			key: "date",
			header: "Date",
			sortable: true,
			width: "110px",
			cell: (t) => <span className='num text-muted'>{formatRelativeDay(t.date)}</span>,
		},
		{
			key: "description",
			header: "Description",
			cell: (t) => (
				<div className='flex items-center gap-3'>
					<CategoryIcon
						icon={t.icon}
						tone={t.tone}
					/>
					<div className='min-w-0'>
						<div className='truncate font-semibold'>{t.description}</div>
						{t.badge && (
							<Badge
								tone={t.badge === "Recurring" ? "info" : "warning"}
								className='mt-0.5'
							>
								{t.badge}
							</Badge>
						)}
					</div>
				</div>
			),
		},
		{
			key: "category",
			header: "Category",
			hideBelow: "lg",
			cell: (t) =>
				t.category ? (
					<Badge
						tone={t.tone}
						dot
					>
						{t.category}
					</Badge>
				) : (
					<Button
						variant='soft'
						size='sm'
						leftIcon={<Tag size={14} />}
					>
						Categorise
					</Button>
				),
		},
		{ key: "account", header: "Account", hideBelow: "xl", cell: (t) => <span className='text-muted'>{t.account}</span> },
		{
			key: "amount",
			header: "Amount",
			align: "right",
			sortable: true,
			cell: (t) => (
				<Money
					value={t.amount}
					tone='auto'
					className='font-bold'
				/>
			),
		},
	];

	return (
		<div className='min-h-screen bg-bg pb-16'>
			<HeroBand
				nav={
					<div className='flex flex-wrap items-center gap-3'>
						<span className='grid h-9 w-9 place-items-center rounded-xl bg-white/15'>
							<Landmark
								size={18}
								aria-hidden
							/>
						</span>
						<span className='font-display text-base font-semibold'>Finance Tracker</span>
						<span className='rounded-full bg-white/15 px-2.5 py-0.5 text-xs font-semibold'>UI kit</span>
						<div className='ml-auto flex items-center gap-2'>
							<IconButton
								icon={resolvedMode === "dark" ? Sun : Moon}
								label={resolvedMode === "dark" ? "Light mode" : "Dark mode"}
								variant='glass'
								shape='round'
								onClick={() => setMode(resolvedMode === "dark" ? "light" : "dark")}
							/>
							<IconButton
								icon={Bell}
								label='Notifications'
								variant='glass'
								shape='round'
							/>
							<Avatar
								name='Keval Patel'
								className='bg-white text-hero-a'
							/>
						</div>
					</div>
				}
				eyebrow='Design system · Option D “Banking Hero”'
				title='Every component, every palette'
				subtitle='Switch the palette, light / dark, density and privacy below - everything re-themes from the tokens.'
				stats={
					<>
						<HeroStat
							label='Net worth'
							value={<Money value={4268540} />}
							size='xl'
							change='+₹1,28,400 this month'
							changeTone='pos'
							direction='up'
						/>
						<HeroStat
							label='Income · this month'
							value={<Money value={185000} />}
							change='12.4%'
							changeTone='pos'
							direction='up'
						/>
						<HeroStat
							label='Expenses'
							value={<Money value={73180} />}
							change='18.9%'
							changeTone='pos'
							direction='down'
						/>
						<HeroStat
							label='Saved'
							value='60.4%'
						/>
					</>
				}
				actions={
					<QuickActions
						actions={[
							{ label: "Expense", icon: ArrowUpRight, onClick: () => setDialog(true) },
							{ label: "Income", icon: ArrowDownLeft, onClick: () => setDialog(true) },
							{ label: "Transfer", icon: ArrowLeftRight, onClick: () => setDialog(true) },
							{ label: "Import", icon: Upload, onClick: () => notify.info("Import") },
							{ label: "Budget", icon: Target, onClick: () => notify.success("Budget saved") },
						]}
					/>
				}
			/>

			<OverlapContent className='space-y-10'>
				{/* THEME */}
				<Card padding='lg'>
					<CardHeader
						title='Theme'
						subtitle='Stored in this browser (localStorage "ft-theme") and applied to <html> - the same settings the Appearance page will use.'
					/>
					<div className='grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)]'>
						<div className='space-y-5'>
							<div>
								<Label>Mode</Label>
								<SegmentedControl
									label='Mode'
									value={prefs.mode}
									onChange={(mode) => setMode(mode)}
									fullWidth
									options={[
										{ value: "light", label: "Light", icon: <Sun size={14} /> },
										{ value: "dark", label: "Dark", icon: <Moon size={14} /> },
										{ value: "system", label: "System" },
									]}
								/>
							</div>
							<div>
								<Label>Number format</Label>
								<SegmentedControl
									label='Number format'
									value={prefs.numberFormat}
									onChange={(numberFormat) => setPrefs({ numberFormat })}
									fullWidth
									options={[
										{ value: "indian", label: "₹12.5 L" },
										{ value: "international", label: "₹1.25 M" },
									]}
								/>
							</div>
							<Switch
								label='Compact density'
								description='Tighter table rows and cards'
								checked={prefs.density === "compact"}
								onCheckedChange={(on) => setPrefs({ density: on ? "compact" : "comfortable" })}
							/>
							<Switch
								label='Hide amounts'
								description='Blurs money (hover to peek)'
								checked={prefs.hideAmounts}
								onCheckedChange={(hideAmounts) => setPrefs({ hideAmounts })}
							/>
							<Switch
								label='Reduce motion'
								checked={prefs.reduceMotion}
								onCheckedChange={(reduceMotion) => setPrefs({ reduceMotion })}
							/>
						</div>
						<div>
							<Label>Colour palette</Label>
							<PalettePicker
								value={prefs.palette}
								onChange={setPalette}
							/>
						</div>
					</div>
				</Card>

				{/* TOKENS */}
				<Section
					id='tokens'
					title='Colour tokens'
					description='Components only use these names (bg-surface, text-muted, bg-primary…). Values change with the palette and mode.'
				>
					<div className='grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7'>
						{TOKENS.map((t) => (
							<div
								key={t}
								className='flex items-center gap-2.5 rounded-xl border border-border bg-surface p-2'
							>
								<span
									className='h-9 w-9 shrink-0 rounded-lg border border-border'
									style={{ background: `rgb(var(--${t}))` }}
								/>
								<code className='truncate text-xs font-semibold text-fg'>{t}</code>
							</div>
						))}
					</div>
				</Section>

				{/* TYPOGRAPHY */}
				<Section
					id='type'
					title='Typography'
				>
					<Card className='space-y-3'>
						<div className='num font-display text-[48px] font-bold leading-none'>
							<Money value={4268540} />
						</div>
						<div className='text-xs text-muted'>Money hero · Sora 700 · tabular numbers</div>
						<div className='font-display text-[30px] font-semibold'>Page title</div>
						<div className='font-display text-base font-semibold'>Card title</div>
						<p className='max-w-2xl text-sm'>
							Body text in Manrope - readable at 14–15 px with comfortable line height. Secondary text uses the muted token.
						</p>
						<p className='text-[13px] text-muted'>Helper / secondary text · 13 px</p>
					</Card>
				</Section>

				{/* BUTTONS */}
				<Section
					id='buttons'
					title='Buttons'
					description='One primary action per screen. White and glass buttons are for the hero band.'
				>
					<Card className='space-y-5'>
						<div className='flex flex-wrap items-center gap-2'>
							<Button leftIcon={<Plus size={16} />}>Add transaction</Button>
							<Button variant='secondary'>Secondary</Button>
							<Button variant='soft'>Soft</Button>
							<Button variant='ghost'>Ghost</Button>
							<Button variant='danger'>Delete</Button>
							<Button variant='danger-soft'>Archive</Button>
							<Button variant='link'>Link</Button>
							<Button loading>Saving</Button>
							<Button disabled>Disabled</Button>
						</div>
						<div className='flex flex-wrap items-center gap-2'>
							<Button size='sm'>Small</Button>
							<Button size='md'>Medium</Button>
							<Button size='lg'>Large</Button>
							<IconButton
								icon={Pencil}
								label='Edit'
							/>
							<IconButton
								icon={Download}
								label='Export'
								variant='secondary'
							/>
							<IconButton
								icon={Plus}
								label='Add'
								variant='primary'
								shape='round'
							/>
							<IconButton
								icon={Trash2}
								label='Delete'
								variant='danger'
							/>
						</div>
						<div className='flex flex-wrap items-center gap-2 rounded-2xl bg-hero p-4'>
							<Button
								variant='white'
								leftIcon={<Plus size={16} />}
							>
								New budget
							</Button>
							<Button
								variant='glass'
								leftIcon={<ChartColumn size={16} />}
							>
								Budget vs actual
							</Button>
							<IconButton
								icon={Search}
								label='Search'
								variant='glass'
								shape='round'
							/>
						</div>
					</Card>
				</Section>

				{/* DISPLAY */}
				<Section
					id='display'
					title='Status, money and progress'
				>
					<div className='grid gap-6 lg:grid-cols-2'>
						<Card className='space-y-4'>
							<Label>Badges</Label>
							<div className='flex flex-wrap gap-2'>
								{(["neutral", "primary", "success", "warning", "danger", "info"] as const).map((t) => (
									<Badge
										key={t}
										tone={t}
										dot
									>
										{t}
									</Badge>
								))}
								{[
									statusStyle(budgetItemStatus, "EXCEEDED"),
									statusStyle(recurringStatus, "PAUSED"),
									statusStyle(fixedDepositStatus, "MATURED"),
								].map((s) => (
									<Badge
										key={s.label}
										tone={s.tone}
										caps
									>
										{s.label}
									</Badge>
								))}
							</div>
							<Label>Money & change</Label>
							<div className='flex flex-wrap items-center gap-4 text-sm'>
								<Money
									value={185000}
									tone='auto'
									sign='always'
									className='font-bold'
								/>
								<Money
									value={-28500}
									tone='signed'
									className='font-bold'
								/>
								<Money
									value={5310000}
									compact
								/>
								<Money
									value={1842.5}
									decimals={2}
								/>
								<Money value={null} />
								<Delta value={12.4} />
								<Delta
									value={18.9}
									upIsGood={false}
								/>
								<Delta value={0} />
							</div>
							<Label>People & categories</Label>
							<div className='flex flex-wrap items-center gap-3'>
								<Avatar name='Keval Patel' />
								<Avatar
									name='Axis Bluechip'
									tone='chart-4'
									size='sm'
								/>
								{(
									[
										[Utensils, "chart-2"],
										[House, "primary"],
										[Zap, "chart-3"],
										[ShoppingBag, "chart-4"],
										[Car, "chart-5"],
										[Wallet, "success"],
									] as const
								).map(([Icon, tone], i) => (
									<CategoryIcon
										key={i}
										icon={Icon}
										tone={tone}
									/>
								))}
								<CategoryIcon
									icon={PiggyBank}
									tone='primary'
									shape='round'
									size='lg'
								/>
							</div>
						</Card>
						<Card className='space-y-4'>
							<Label>Progress</Label>
							{[
								["Groceries", 82],
								["Dining out", 98],
								["Shopping", 118],
							].map(([name, value]) => (
								<div key={name as string}>
									<div className='mb-1.5 flex justify-between text-sm'>
										<span className='font-semibold'>{name}</span>
										<span className='num text-muted'>{value}%</span>
									</div>
									<Progress
										value={value as number}
										tone={usageTone(value as number)}
										label={`${name} used`}
										marker={70}
									/>
								</div>
							))}
							<div className='flex flex-wrap items-center gap-6 pt-2'>
								<ProgressRing
									value={75}
									label='Household used'
								/>
								<ProgressRing
									value={109}
									tone='danger'
									label='Lifestyle used'
								/>
								<ProgressRing
									value={92}
									tone='warning'
									size={80}
									thickness={8}
									label='Travel used'
								/>
								<ProgressRing
									value={15}
									tone='success'
									size={48}
									thickness={5}
									label='Loan repaid'
								/>
							</div>
						</Card>
					</div>
				</Section>

				{/* CARDS */}
				<Section
					id='cards'
					title='Cards and states'
				>
					<div className='grid gap-4 sm:grid-cols-2 xl:grid-cols-4'>
						<StatCard
							label='Income'
							icon={ArrowDownLeft}
							tone='success'
							value={<Money value={185000} />}
							delta={<Delta value={12.4} />}
							hint='vs ₹1,64,600 in October'
						/>
						<StatCard
							label='Expenses'
							icon={ArrowUpRight}
							tone='danger'
							value={<Money value={73180} />}
							delta={
								<Delta
									value={-18.9}
									upIsGood={false}
								/>
							}
							hint='vs ₹90,240 in October'
						>
							<Progress
								value={73}
								size='sm'
								tone='danger'
								label='of budget'
							/>
						</StatCard>
						<StatCard
							label='Net worth'
							icon={Scale}
							value={
								<Money
									value={4268540}
									compact
								/>
							}
							onClick={() => notify.info("Open net worth")}
							hint='Click me'
						/>
						<StatCard
							label='Loading'
							value=''
							loading
						/>
					</div>
					<div className='mt-4 grid gap-4 lg:grid-cols-3'>
						<Card>
							<CardHeader
								title='Card with header'
								subtitle='Subtitle text'
								actions={<Button variant='link'>View all</Button>}
							/>
							<div className='space-y-2'>
								<Skeleton className='h-3 w-2/3' />
								<Skeleton className='h-3 w-1/2' />
								<Skeleton className='h-8 w-full' />
							</div>
						</Card>
						<EmptyState
							title='No budgets yet'
							description='Plan your monthly spending per category.'
							action={<Button leftIcon={<Plus size={16} />}>Create budget</Button>}
						/>
						<ErrorState
							message='Could not load the overview.'
							onRetry={() => notify.info("Retry")}
						/>
					</div>
					<div className='mt-4 grid gap-3 md:grid-cols-2'>
						<SkeletonCard className='max-w-sm' />
						<div className='space-y-2'>
							<Alert tone='info'>Added automatically by the recurring transaction House rent.</Alert>
							<Alert
								tone='danger'
								title='Invalid email or password'
							>
								Check the spelling and try again.
							</Alert>
						</div>
					</div>
				</Section>

				{/* FORMS */}
				<Section
					id='forms'
					title='Forms'
					description='44 px touch targets on phones, visible focus ring, labels wired to inputs.'
				>
					<Card>
						<div className='grid gap-5 md:grid-cols-2 xl:grid-cols-3'>
							<FormField
								label='Description'
								hint='What was it for?'
							>
								<Input
									placeholder='e.g. BESCOM electricity'
									defaultValue='BESCOM electricity – Nov'
								/>
							</FormField>
							<FormField
								label='Amount'
								error='Enter an amount greater than 0'
								required
							>
								<Input
									inputMode='decimal'
									placeholder='0.00'
									leftIcon={<span className='text-sm font-semibold'>₹</span>}
								/>
							</FormField>
							<FormField label='Account'>
								<Select
									placeholder='All accounts'
									options={[
										{ value: 1, label: "HDFC Savings" },
										{ value: 2, label: "ICICI Salary" },
									]}
								/>
							</FormField>
							<FormField label='Category (searchable)'>
								<Combobox
									options={CATEGORY_OPTIONS}
									value={category}
									onChange={setCategory}
									clearable
								/>
							</FormField>
							<FormField label='Date'>
								<DateInput defaultValue={today.toISOString().slice(0, 10)} />
							</FormField>
							<div>
								<Label>Period</Label>
								<DateRangePicker
									value={range}
									onChange={setRange}
								/>
							</div>
							<FormField label='Notes'>
								<Textarea placeholder='Optional' />
							</FormField>
							<div className='space-y-4'>
								<Checkbox
									label='Add another after saving'
									checked={agree}
									onCheckedChange={setAgree}
								/>
								<Switch
									label='Email me when a budget is near its limit'
									checked={notifyOn}
									onCheckedChange={setNotifyOn}
								/>
							</div>
							<div className='space-y-3'>
								<Label>Segmented</Label>
								<SegmentedControl
									label='Status'
									value={status}
									onChange={setStatus}
									options={[
										{ value: "ACTIVE", label: "Active", count: 3 },
										{ value: "ARCHIVED", label: "Archived", count: 1 },
										{ value: "ALL", label: "All", count: 4 },
									]}
								/>
								<Label>Inline edit (click)</Label>
								<InlineEdit
									label='Description'
									value={description}
									onSave={setDescription}
								/>
							</div>
						</div>
						<div className='mt-6'>
							<Tabs defaultValue='all'>
								<TabsList aria-label='Transaction types'>
									<TabsTrigger
										value='all'
										count={248}
									>
										All
									</TabsTrigger>
									<TabsTrigger
										value='income'
										count={14}
									>
										Income
									</TabsTrigger>
									<TabsTrigger
										value='expense'
										count={226}
									>
										Expenses
									</TabsTrigger>
									<TabsTrigger
										value='uncat'
										count={12}
									>
										Uncategorised
									</TabsTrigger>
								</TabsList>
								<TabsContent value='all'>Tab content: all transactions.</TabsContent>
								<TabsContent value='income'>Tab content: income.</TabsContent>
								<TabsContent value='expense'>Tab content: expenses.</TabsContent>
								<TabsContent value='uncat'>Tab content: uncategorised.</TabsContent>
							</Tabs>
						</div>
					</Card>
				</Section>

				{/* OVERLAYS */}
				<Section
					id='overlays'
					title='Dialogs, sheets and menus'
					description='Dialogs are centred on tablet / desktop and become bottom sheets on phones.'
				>
					<Card className='flex flex-wrap items-center gap-3'>
						<Button onClick={() => setDialog(true)}>Open dialog</Button>
						<Button
							variant='danger-soft'
							onClick={() => setConfirm(true)}
						>
							Confirm delete
						</Button>
						<Button
							variant='secondary'
							onClick={() => setSheet(true)}
						>
							Open sheet
						</Button>
						<ActionMenu
							label='Actions for Swiggy'
							items={[
								{ label: "Edit", icon: Pencil, onSelect: () => notify.info("Edit") },
								{ label: "Duplicate", icon: Copy, onSelect: () => notify.info("Duplicate") },
								{ label: "Split", icon: Split, onSelect: () => notify.info("Split") },
								{ label: "Delete", icon: Trash2, danger: true, separatorBefore: true, onSelect: () => setConfirm(true) },
							]}
						/>
						<Tooltip content='HDFC Savings ₹2,45,000 · ICICI Salary ₹98,000'>
							<Button variant='ghost'>Tooltip (hover / focus / tap)</Button>
						</Tooltip>
						<Popover>
							<PopoverTrigger asChild>
								<Button variant='ghost'>Popover</Button>
							</PopoverTrigger>
							<PopoverContent className='w-64 text-sm'>
								<div className='font-semibold'>Account balances</div>
								<div className='mt-2 flex justify-between'>
									<span className='text-muted'>HDFC Savings</span>
									<Money value={245000} />
								</div>
								<div className='flex justify-between'>
									<span className='text-muted'>ICICI Salary</span>
									<Money value={98000} />
								</div>
							</PopoverContent>
						</Popover>
						<Button
							variant='ghost'
							onClick={() => notify.success("Transaction saved")}
						>
							Toast
						</Button>
					</Card>
				</Section>

				{/* DATA */}
				<Section
					id='data'
					title='Tables, lists and filters'
					description='The same data is a table on tablets / desktops and a day-grouped card list on phones.'
				>
					<Card padding='none'>
						<div className='border-b border-border p-4'>
							<FilterBar
								search={
									<SearchInput
										value={search}
										onValueChange={setSearch}
										placeholder='Search transactions'
										shortcut='Ctrl K'
									/>
								}
								chips={
									<>
										<FilterChip
											label='Date'
											value='This month'
										/>
										<FilterChip
											label='Account'
											value={accountFilter}
											onClear={() => setAccountFilter("")}
										>
											{(close) => (
												<div className='space-y-1'>
													{["HDFC Savings", "ICICI Salary", "HDFC Credit"].map((a) => (
														<button
															key={a}
															type='button'
															onClick={() => {
																setAccountFilter(a);
																close();
															}}
															className='block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-surface-2'
														>
															{a}
														</button>
													))}
												</div>
											)}
										</FilterChip>
										<FilterChip label='Category' />
									</>
								}
								sheet={
									<>
										<FormField label='Account'>
											<Select
												value={accountFilter}
												onChange={(e) => setAccountFilter(e.target.value)}
												placeholder='All accounts'
												options={["HDFC Savings", "ICICI Salary", "HDFC Credit"].map((a) => ({ value: a, label: a }))}
											/>
										</FormField>
										<Switch
											label='Only uncategorised'
											checked={false}
											onCheckedChange={() => undefined}
										/>
									</>
								}
								activeCount={accountFilter ? 2 : 1}
								onClearAll={() => setAccountFilter("")}
							/>
						</div>
						<ResponsiveList
							caption='Demo transactions'
							columns={columns}
							rows={rows}
							selection={{ selected, onChange: setSelected, rowLabel: (t: DemoTxn) => `Select ${t.description}` }}
							rowActions={(t) => (
								<ActionMenu
									label={`Actions for ${t.description}`}
									items={[
										{ label: "Edit", icon: Pencil, onSelect: () => setDialog(true) },
										{ label: "Duplicate", icon: Copy, onSelect: () => undefined },
										{ label: "Delete", icon: Trash2, danger: true, separatorBefore: true, onSelect: () => setConfirm(true) },
									]}
								/>
							)}
							empty={
								<EmptyState
									bordered={false}
									compact
									title='No transactions match'
									description='Try another search.'
								/>
							}
							groupBy={(t) => t.date}
							renderGroupHeader={(key) => <span className='text-xs font-bold text-muted'>{formatRelativeDay(key)}</span>}
							renderCard={(t) => (
								<div className='flex items-center gap-3 px-4 py-3'>
									<CategoryIcon
										icon={t.icon}
										tone={t.tone}
									/>
									<div className='min-w-0 flex-1'>
										<div className='truncate text-sm font-semibold'>{t.description}</div>
										<div className='truncate text-xs text-muted'>
											{t.category || <span className='font-semibold text-warning'>Needs a category</span>} · {t.account}
										</div>
									</div>
									<Money
										value={t.amount}
										tone='auto'
										className='text-sm font-bold'
									/>
								</div>
							)}
						/>
						<Pagination
							className='border-t border-border'
							page={page}
							totalPages={13}
							totalRecords={248}
							pageSize={pageSize}
							onPageChange={setPage}
							onPageSizeChange={setPageSize}
							recordLabel='transactions'
						/>
					</Card>
					<SelectionBar
						count={selected.length}
						onClear={() => setSelected([])}
					>
						<SelectionBar.Action
							icon={<Tag size={15} />}
							onClick={() => undefined}
						>
							Categorise
						</SelectionBar.Action>
						<SelectionBar.Action
							icon={<Download size={15} />}
							onClick={() => undefined}
						>
							Export
						</SelectionBar.Action>
						<SelectionBar.Action
							icon={<Trash2 size={15} />}
							danger
							onClick={() => setConfirm(true)}
						>
							Delete
						</SelectionBar.Action>
					</SelectionBar>
				</Section>

				{/* OPTION D PIECES */}
				<Section
					id='hero'
					title='Option D pieces'
					description='Account cards, month switcher and the phone header.'
				>
					<div className='grid grid-cols-[minmax(0,1fr)] gap-6 xl:grid-cols-[minmax(0,1fr)_390px]'>
						<div className='min-w-0 space-y-6'>
							<Card>
								<CardHeader
									title='Accounts'
									subtitle='Balances as of today'
									actions={<Button variant='link'>Manage</Button>}
								/>
								<AccountCarousel>
									<AccountCard
										name='HDFC Savings'
										balance={245000}
										mask='4821'
										variant={1}
									/>
									<AccountCard
										name='ICICI Salary'
										balance={98000}
										mask='1190'
										variant={2}
									/>
									<AccountCard
										name='SBI Joint'
										balance={41200}
										mask='7734'
										variant={3}
									/>
									<AccountCard
										name='HDFC Credit'
										balance={-18230}
										mask='5512'
										variant={4}
									/>
								</AccountCarousel>
							</Card>
							<div className='rounded-card bg-hero p-5'>
								<MonthSwitcher
									value={month}
									onChange={setMonth}
									className='max-w-sm'
								/>
							</div>
							<Card>
								<MonthSwitcher
									value={month}
									onChange={setMonth}
									variant='surface'
									className='max-w-sm'
								/>
							</Card>
						</div>
						<div
							className='overflow-hidden rounded-[32px] border-[10px] border-fg/90 bg-bg shadow-pop'
							aria-label='Phone preview'
						>
							<MobileHero
								title='Transactions'
								actions={
									<>
										<IconButton
											icon={Search}
											label='Search'
											variant='glass'
											shape='round'
										/>
										<IconButton
											icon={Plus}
											label='Add'
											variant='white'
											shape='round'
										/>
									</>
								}
							>
								<MonthSwitcher
									value={month}
									onChange={setMonth}
								/>
								<div className='mt-4 grid grid-cols-2 gap-3'>
									<div className='rounded-2xl bg-white/10 p-3'>
										<div className='text-xs text-hero-fg/70'>Money in</div>
										<Money
											value={186842}
											compact
											sign='always'
											className='font-display text-lg font-semibold text-hero-pos'
										/>
									</div>
									<div className='rounded-2xl bg-white/10 p-3'>
										<div className='text-xs text-hero-fg/70'>Money out</div>
										<Money
											value={-55982}
											className='font-display text-lg font-semibold text-hero-neg'
										/>
									</div>
								</div>
							</MobileHero>
							<ul className='m-4 divide-y divide-border rounded-card border border-border bg-surface'>
								{TXNS.slice(0, 4).map((t) => (
									<li
										key={t.id}
										className='flex items-center gap-3 px-4 py-3'
									>
										<CategoryIcon
											icon={t.icon}
											tone={t.tone}
										/>
										<div className='min-w-0 flex-1'>
											<div className='truncate text-sm font-semibold'>{t.description}</div>
											<div className='text-xs text-muted'>{t.category || "Needs a category"}</div>
										</div>
										<Money
											value={t.amount}
											tone='auto'
											className='text-sm font-bold'
										/>
									</li>
								))}
							</ul>
						</div>
					</div>
				</Section>
			</OverlapContent>

			<ResponsiveDialog
				open={dialog}
				onOpenChange={setDialog}
				title='Add transaction'
				description='Saved to your transactions and reports instantly.'
				size='xl'
				footer={
					<div className='flex items-center justify-between gap-3'>
						<Checkbox
							label='Add another'
							checked={agree}
							onCheckedChange={setAgree}
						/>
						<div className='flex gap-2'>
							<Button
								variant='secondary'
								onClick={() => setDialog(false)}
							>
								Cancel
							</Button>
							<Button
								onClick={() => {
									setDialog(false);
									notify.success("Transaction saved");
								}}
							>
								Save transaction
							</Button>
						</div>
					</div>
				}
			>
				<div className='space-y-4'>
					<SegmentedControl
						label='Type'
						value='expense'
						onChange={() => undefined}
						fullWidth
						options={[
							{ value: "expense", label: "Expense", icon: <ArrowUpRight size={15} /> },
							{ value: "income", label: "Income", icon: <ArrowDownLeft size={15} /> },
							{ value: "transfer", label: "Transfer", icon: <ArrowLeftRight size={15} /> },
						]}
					/>
					<div className='rounded-2xl bg-hero-soft px-4 py-5 text-center text-white'>
						<div className='text-xs text-white/70'>Amount</div>
						<div className='num font-display text-[34px] font-bold'>₹ 2,310</div>
					</div>
					<div className='grid gap-4 sm:grid-cols-2'>
						<FormField label='Description'>
							<Input defaultValue='BESCOM electricity – Nov' />
						</FormField>
						<FormField label='Category'>
							<Combobox
								options={CATEGORY_OPTIONS}
								value={category}
								onChange={setCategory}
							/>
						</FormField>
						<FormField label='Account'>
							<Select
								options={[
									{ value: 1, label: "HDFC Savings" },
									{ value: 2, label: "ICICI Salary" },
								]}
							/>
						</FormField>
						<FormField label='Date'>
							<DateInput defaultValue={today.toISOString().slice(0, 10)} />
						</FormField>
					</div>
				</div>
			</ResponsiveDialog>

			<ConfirmDialog
				open={confirm}
				title='Delete transaction'
				variant='danger'
				confirmText='Yes, delete'
				message={
					<>
						<span className='font-semibold'>Swiggy · Dinner</span> (₹640) will be removed from your reports.
					</>
				}
				onConfirm={() => {
					setConfirm(false);
					notify.success("Deleted");
				}}
				onCancel={() => setConfirm(false)}
			/>

			<Sheet
				open={sheet}
				onOpenChange={setSheet}
				title='More'
				description='Bottom sheet (phones) - e.g. the More menu or filters'
			>
				<div className='grid grid-cols-4 gap-2'>
					{[
						[Target, "Budgets"],
						[Landmark, "Loans"],
						[PiggyBank, "Fixed deposits"],
						[Wallet, "Accounts"],
						[Tag, "Categories"],
						[Upload, "Import"],
					].map(([Icon, label]) => {
						const I = Icon as typeof Target;
						return (
							<button
								key={label as string}
								type='button'
								className='flex flex-col items-center gap-1.5 rounded-2xl p-2 text-center text-xs font-semibold text-muted'
							>
								<span className='grid h-11 w-11 place-items-center rounded-2xl bg-surface-2 text-fg'>
									<I size={19} />
								</span>
								{label as string}
							</button>
						);
					})}
				</div>
			</Sheet>
		</div>
	);
}
