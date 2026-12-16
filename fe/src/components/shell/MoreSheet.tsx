import { Link, useLocation } from "react-router-dom";
import { LogOut, Moon, Palette, Sun } from "lucide-react";
import { cn } from "../../lib/cn";
import { isNavItemActive, NAV_SECTIONS } from "../../app/navigation";
import { fullName, useCurrentUser, useLogout } from "../../app/session";
import { useTheme } from "../../theme";
import { Avatar } from "../ui/Avatar";
import { IconButton } from "../ui/IconButton";
import { Sheet } from "../ui/Sheet";

interface Props {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	onAppearance: () => void;
}

/** Phone "More": every page as tiles, plus the account (appearance, dark mode, log out). */
export function MoreSheet({ open, onOpenChange, onAppearance }: Props) {
	const { pathname, search } = useLocation();
	const user = useCurrentUser();
	const logout = useLogout();
	const { toggleMode, prefs, resolvedMode } = useTheme();
	const dark = prefs.mode === "dark" || (prefs.mode === "system" && resolvedMode === "dark");
	const name = fullName(user);

	return (
		<Sheet
			open={open}
			onOpenChange={onOpenChange}
			title='More'
			data-testid='more-sheet'
		>
			<div className='mb-5 flex items-center gap-3 rounded-2xl bg-surface-2 p-3'>
				<Avatar name={name} />
				<div className='min-w-0 flex-1'>
					<div className='truncate font-semibold text-fg'>{name}</div>
					{user.email && <div className='truncate text-xs text-muted'>{user.email}</div>}
				</div>
				<IconButton
					icon={Palette}
					label='Appearance'
					onClick={() => {
						onOpenChange(false);
						onAppearance();
					}}
				/>
				<IconButton
					icon={dark ? Sun : Moon}
					label={dark ? "Light mode" : "Dark mode"}
					onClick={toggleMode}
				/>
				<IconButton
					icon={LogOut}
					label='Log out'
					variant='danger'
					onClick={logout}
				/>
			</div>
			<div className='space-y-5'>
				{NAV_SECTIONS.map((section) => (
					<section
						key={section.key}
						aria-labelledby={`more-${section.key}`}
					>
						<h3
							id={`more-${section.key}`}
							className='mb-2 px-1 text-[11px] font-bold uppercase tracking-wider text-subtle'
						>
							{section.label}
						</h3>
						<ul className='grid grid-cols-4 gap-1 sm:grid-cols-6'>
							{section.items.map((item) => {
								const active = isNavItemActive(item, pathname, search);
								const Icon = item.icon;
								return (
									<li key={item.key}>
										<Link
											to={item.to}
											onClick={() => onOpenChange(false)}
											aria-current={active ? "page" : undefined}
											className='flex flex-col items-center gap-1.5 rounded-2xl p-1.5 text-center text-[11.5px] font-semibold leading-tight text-muted hover:bg-surface-2'
										>
											<span
												className={cn(
													"grid h-12 w-12 place-items-center rounded-2xl",
													active ? "bg-primary text-primary-fg" : "bg-surface-2 text-fg",
												)}
											>
												<Icon
													size={20}
													aria-hidden
												/>
											</span>
											<span className={cn(active && "text-primary")}>{item.label}</span>
										</Link>
									</li>
								);
							})}
						</ul>
					</section>
				))}
			</div>
		</Sheet>
	);
}

export default MoreSheet;
