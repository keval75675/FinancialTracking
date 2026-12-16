import { ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft, ChevronRight, LogOut } from "lucide-react";
import { navItem, NavItem } from "../../app/navigation";
import { useLogout } from "../../app/session";
import { cn } from "../../lib/cn";
import { PageLayout } from "../shell/PageLayout";
import { useShell } from "../shell/ShellContext";
import { Card } from "../ui/Card";
import { IconButton } from "../ui/IconButton";

/** the own settings (pages of this layout) and the data set-up pages linked from the menu */
export const SETTINGS_MENU: { key: string; label: string; items: NavItem[] }[] = [
	{ key: "you", label: "You", items: ["profile", "appearance", "region", "security"].map(navItem) },
	{
		key: "data",
		label: "Data",
		items: [
			navItem("accounts"),
			navItem("categories"),
			{ ...navItem("investment-accounts"), label: "Investment accounts" },
			{ ...navItem("investments"), label: "Investment master" },
		],
	},
];

function MenuLink({ item, active, phone }: { item: NavItem; active: boolean; phone?: boolean }) {
	const Icon = item.icon;
	return (
		<Link
			to={item.to}
			aria-current={active ? "page" : undefined}
			className={cn(
				"flex items-center gap-3 rounded-xl px-3 text-sm font-semibold transition",
				phone ? "min-h-[56px] py-2" : "h-11",
				active ? "bg-primary/10 text-primary" : "text-muted hover:bg-surface-2 hover:text-fg",
			)}
		>
			<span className={cn("grid shrink-0 place-items-center", phone && "h-9 w-9 rounded-xl bg-surface-2 text-fg")}>
				<Icon
					size={phone ? 17 : 18}
					aria-hidden
				/>
			</span>
			<span className='min-w-0 flex-1'>
				<span className={cn("block", phone && "text-fg")}>{item.label}</span>
				{phone && item.description && <span className='block truncate text-xs font-normal text-muted'>{item.description}</span>}
			</span>
			{phone && (
				<ChevronRight
					size={16}
					aria-hidden
					className='text-subtle'
				/>
			)}
		</Link>
	);
}

/** The settings menu: a side card on desktop, the whole page (list → detail) on phones. */
export function SettingsMenu({ phone }: { phone?: boolean }) {
	const { pathname } = useLocation();
	const logout = useLogout();
	return (
		<nav
			aria-label='Settings'
			className={cn(phone ? "space-y-4" : "space-y-3")}
		>
			{SETTINGS_MENU.map((group) => (
				<Card
					key={group.key}
					padding='sm'
					className='p-2'
				>
					<h2 className='px-3 pb-1 pt-2 text-[11px] font-bold uppercase tracking-wider text-subtle'>{group.label}</h2>
					<ul>
						{group.items.map((item) => (
							<li key={item.key}>
								<MenuLink
									item={item}
									active={pathname === item.to}
									phone={phone}
								/>
							</li>
						))}
					</ul>
				</Card>
			))}
			{phone && (
				<button
					type='button'
					onClick={logout}
					className='flex h-12 w-full items-center justify-center gap-2 rounded-card border border-border bg-surface text-sm font-semibold text-danger shadow-card'
				>
					<LogOut
						size={16}
						aria-hidden
					/>
					Log out
				</button>
			)}
		</nav>
	);
}

interface Props {
	/** nav key of the section on screen: "profile" | "appearance" | "region" | "security" */
	section: string;
	/** one line under the section title */
	description?: string;
	children: ReactNode;
}

/**
 * Settings page frame. Desktop: "Settings" hero, the menu on the left, the section on the right.
 * Phones: the section title in the header with a back button to the settings list.
 */
export function SettingsLayout({ section, description, children }: Props) {
	const { isDesktop } = useShell();
	const navigate = useNavigate();
	const current = navItem(section);

	if (!isDesktop) {
		return (
			<PageLayout
				title={current.label}
				subtitle={description}
				mobileLeading={
					<IconButton
						icon={ArrowLeft}
						label='Back to settings'
						variant='glass'
						shape='round'
						onClick={() => navigate("/settings")}
					/>
				}
			>
				<div className='space-y-4'>{children}</div>
			</PageLayout>
		);
	}

	return (
		<PageLayout
			title='Settings'
			subtitle='Personalise how Finance Tracker looks and works'
		>
			<div className='grid grid-cols-1 items-start gap-5 md:grid-cols-[240px_minmax(0,1fr)] lg:grid-cols-[260px_minmax(0,1fr)]'>
				<div className='md:sticky md:top-4'>
					<SettingsMenu />
				</div>
				<div className='min-w-0'>
					<h2 className='sr-only'>{current.label}</h2>
					<div className='space-y-5'>{children}</div>
				</div>
			</div>
		</PageLayout>
	);
}

/** A card of a settings page: title, one line and the controls. */
export function SettingsCard({
	title,
	description,
	children,
	className,
}: {
	title: string;
	description?: string;
	children: ReactNode;
	className?: string;
}) {
	return (
		<Card
			className={className}
			aria-label={title}
		>
			<h3 className='font-display text-base font-semibold text-fg'>{title}</h3>
			{description && <p className='mt-0.5 text-[13px] text-muted'>{description}</p>}
			<div className='mt-4'>{children}</div>
		</Card>
	);
}

export default SettingsLayout;
