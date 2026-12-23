package xyz.agartha.emotes;

import org.bukkit.Location;
import org.bukkit.block.Block;
import org.bukkit.entity.Player;
import org.bukkit.util.Vector;

/** Finds a safe spot in front of a player for a partner. */
final class Placement {
	private static final int TURNS = 8;

	private Placement() {}

	static boolean ready(Player player) {
		return !player.isDead() && !player.isInsideVehicle() && !player.isSleeping() && !player.isGliding() && !player.isSwimming()
				&& player.getFallDistance() < 1 && !player.getLocation().subtract(0, 0.1, 0).getBlock().isPassable();
	}

	/** Where the partner has to stand, facing the player, or null if there is no room. Starts with the way the player looks. */
	static Location opposite(Player player, double apart) {
		Location here = player.getLocation();
		for (int i = 0; i < TURNS; i++) {
			float yaw = here.getYaw() + (i % 2 == 0 ? 1 : -1) * ((i + 1) / 2) * 360f / TURNS;
			double angle = Math.toRadians(yaw);
			Location spot = here.clone().add(new Vector(-Math.sin(angle), 0, Math.cos(angle)).multiply(apart));
			spot.setYaw(yaw + 180);
			spot.setPitch(0);
			if (free(spot))
				return spot;
		}
		return null;
	}

	private static boolean free(Location spot) {
		for (double x : new double[] {-0.3, 0.3})
			for (double z : new double[] {-0.3, 0.3}) {
				Block feet = spot.clone().add(x, 0.01, z).getBlock();
				if (!open(feet) || !open(feet.getRelative(0, 1, 0)))
					return false;
			}
		return spot.clone().subtract(0, 0.1, 0).getBlock().isSolid();
	}

	private static boolean open(Block block) {
		return block.isPassable() && !block.isLiquid() && block.getType() != org.bukkit.Material.FIRE && block.getType() != org.bukkit.Material.SOUL_FIRE
				&& block.getType() != org.bukkit.Material.SWEET_BERRY_BUSH && block.getType() != org.bukkit.Material.POWDER_SNOW;
	}
}
