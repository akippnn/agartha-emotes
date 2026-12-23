package xyz.agartha.emotes;

import com.zigythebird.playeranimcore.animation.Animation;
import java.util.Arrays;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Stream;
import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.event.ClickEvent;
import net.kyori.adventure.text.format.NamedTextColor;
import net.kyori.adventure.text.format.TextDecoration;
import org.bukkit.Location;
import org.bukkit.NamespacedKey;
import org.bukkit.Sound;
import org.bukkit.command.Command;
import org.bukkit.command.CommandSender;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.entity.EntityDamageEvent;
import org.bukkit.event.player.PlayerInteractEntityEvent;
import org.bukkit.event.player.PlayerQuitEvent;
import org.bukkit.inventory.EquipmentSlot;
import org.bukkit.persistence.PersistentDataType;
import org.bukkit.plugin.java.JavaPlugin;

/** Commands and clicks. A partner emote only starts after the other player said yes. */
public final class AgarthaEmotes extends JavaPlugin implements Listener {
	private static final double REACH = 6;
	private static final double HINT_RANGE = 8;
	private static final long REQUEST_MILLIS = 30_000;
	private static final long PAUSE_MILLIS = 3_000;
	/** Ticks between placing two players and starting, so that clients do not take the move for walking away. */
	private static final long SETTLE = 6;

	private record Request(UUID from, String emote, long until) {}

	private final Map<UUID, Request> requests = new HashMap<>();
	private final Map<UUID, Long> lastAsked = new HashMap<>();
	private final Map<UUID, Dance> hinted = new HashMap<>();
	private NamespacedKey refuses;
	private Dances dances;
	private Partners partners;

	@Override
	public void onEnable() {
		saveDefaultConfig();
		refuses = new NamespacedKey(this, "refuses");
		dances = new Dances(this);
		partners = new Partners(this);
		getServer().getPluginManager().registerEvents(this, this);
		getServer().getScheduler().runTaskTimer(this, this::hint, 40, 20);
		getLogger().info("Loaded " + partners.all().size() + " partner emotes");
	}

	@Override
	public void onDisable() {
		if (dances != null)
			dances.close();
	}

	@Override
	public boolean onCommand(CommandSender sender, Command command, String label, String[] args) {
		if (command.getName().equals("agarthaemotes")) {
			reloadConfig();
			partners = new Partners(this);
			sender.sendMessage(Component.text("Loaded " + partners.all().size() + " partner emotes."));
			return true;
		}
		if (!(sender instanceof Player player)) {
			sender.sendMessage(Component.text("Only players can do this."));
			return true;
		}
		if (command.getName().equals("dance"))
			dance(player, args);
		else
			together(player, args);
		return true;
	}

	private void dance(Player player, String[] args) {
		if (args.length == 0) {
			Menus.showDances(player);
			return;
		}
		String rest = String.join(" ", Arrays.copyOfRange(args, 1, args.length));
		switch (args[0]) {
			case "start" -> {
				Animation emote = Menus.dances().get(rest);
				if (emote == null)
					say(player, "There is no dance called " + rest + ".");
				else
					dances.start(player, emote);
			}
			case "join" -> {
				Player other = getServer().getPlayerExact(rest);
				if (other == null || !near(player, other))
					say(player, "They are too far away.");
				else
					join(player, other);
			}
			case "stop" -> dances.leave(player);
			default -> say(player, "/dance, /dance start NAME, /dance join PLAYER or /dance stop");
		}
	}

	private void together(Player player, String[] args) {
		if (args.length == 0) {
			Collection<Player> near = player.getWorld().getNearbyPlayers(player.getLocation(), REACH, other -> other != player && near(player, other));
			if (near.isEmpty())
				say(player, "Stand near someone first.");
			else
				Menus.showPlayers(player, near);
			return;
		}
		if (args.length == 1 && args[0].equals("accept")) {
			accept(player);
			return;
		}
		if (args.length == 1 && args[0].equals("decline")) {
			Request request = requests.remove(player.getUniqueId());
			Player from = request == null ? null : getServer().getPlayer(request.from);
			if (from != null)
				say(from, player.getName() + " does not want to right now.");
			return;
		}
		if (args.length == 1 && (args[0].equals("off") || args[0].equals("on"))) {
			if (args[0].equals("off"))
				player.getPersistentDataContainer().set(refuses, PersistentDataType.BOOLEAN, true);
			else
				player.getPersistentDataContainer().remove(refuses);
			say(player, args[0].equals("off") ? "Nobody can ask you now. /together on changes it back." : "Others can ask you again.");
			return;
		}
		Player other = getServer().getPlayerExact(args[0]);
		if (other == null || other == player || !near(player, other))
			say(player, "They are too far away.");
		else if (args.length == 1)
			Menus.showPartners(player, other, partners.all().keySet());
		else
			ask(player, other, String.join(" ", Arrays.copyOfRange(args, 1, args.length)));
	}

	private void ask(Player player, Player other, String emote) {
		long now = System.currentTimeMillis();
		if (!partners.all().containsKey(emote)) {
			say(player, "There is no partner emote called " + emote + ".");
			return;
		}
		if (other.getPersistentDataContainer().has(refuses)) {
			say(player, other.getName() + " does not take requests.");
			return;
		}
		if (now - lastAsked.getOrDefault(player.getUniqueId(), 0L) < PAUSE_MILLIS) {
			say(player, "Wait a moment before you ask again.");
			return;
		}
		lastAsked.put(player.getUniqueId(), now);
		requests.put(other.getUniqueId(), new Request(player.getUniqueId(), emote, now + REQUEST_MILLIS));
		say(player, "You asked " + other.getName() + ": " + emote);
		other.playSound(other.getLocation(), Sound.BLOCK_NOTE_BLOCK_BELL, 0.6f, 1.4f);
		other.sendMessage(Component.text(player.getName() + " asks you: " + emote + "  ", NamedTextColor.AQUA)
				.append(Component.text("[Accept]", NamedTextColor.GREEN, TextDecoration.BOLD).clickEvent(ClickEvent.runCommand("/together accept")))
				.append(Component.text("  "))
				.append(Component.text("[No]", NamedTextColor.GRAY).clickEvent(ClickEvent.runCommand("/together decline"))));
		other.sendActionBar(Component.text("Right-click " + player.getName() + " to accept: " + emote, NamedTextColor.GREEN));
	}

	private void accept(Player player) {
		Request request = requests.remove(player.getUniqueId());
		Player from = request == null || request.until < System.currentTimeMillis() ? null : getServer().getPlayer(request.from);
		Partners.Pair pair = from == null ? null : partners.all().get(request.emote);
		if (pair == null) {
			say(player, "Nobody is asking you right now.");
			return;
		}
		Location spot = near(player, from) && Placement.ready(player) && Placement.ready(from) ? Placement.opposite(from, pair.apart()) : null;
		if (spot == null) {
			say(player, "There is no room for that. Stand together on flat ground.");
			say(from, "There is no room for that. Stand together on flat ground.");
			return;
		}
		Location own = from.getLocation();
		own.setYaw(spot.getYaw() - 180);
		own.setPitch(0);
		from.teleport(own);
		player.teleport(spot);
		from.setBodyYaw(own.getYaw());
		player.setBodyYaw(spot.getYaw());
		getServer().getScheduler().runTaskLater(this, () -> {
			if (from.isOnline() && player.isOnline())
				dances.startPair(from, pair.first(), player, pair.second());
		}, SETTLE);
	}

	private void join(Player player, Player other) {
		Dance dance = dances.of(other);
		if (dance == null || dance.pair)
			say(player, other.getName() + " is not dancing.");
		else if (dances.of(player) != dance)
			dances.join(player, dance);
	}

	/** An empty hand joins a dancer, accepts a request, or opens the partner menu while sneaking. */
	@EventHandler(priority = EventPriority.HIGH, ignoreCancelled = true)
	public void onClick(PlayerInteractEntityEvent event) {
		Player player = event.getPlayer();
		if (event.getHand() != EquipmentSlot.HAND || !(event.getRightClicked() instanceof Player other) || !getServer().getOnlinePlayers().contains(other)
				|| !player.getInventory().getItemInMainHand().isEmpty())
			return;
		Request request = requests.get(player.getUniqueId());
		Dance dance = dances.of(other);
		if (request != null && request.from.equals(other.getUniqueId()) && request.until > System.currentTimeMillis())
			accept(player);
		else if (player.isSneaking())
			Menus.showPartners(player, other, partners.all().keySet());
		else if (dance != null && !dance.pair && dances.of(player) != dance)
			join(player, other);
	}

	@EventHandler
	public void onQuit(PlayerQuitEvent event) {
		UUID id = event.getPlayer().getUniqueId();
		dances.leave(event.getPlayer());
		requests.remove(id);
		lastAsked.remove(id);
		hinted.remove(id);
	}

	@EventHandler(priority = EventPriority.MONITOR, ignoreCancelled = true)
	public void onDamage(EntityDamageEvent event) {
		if (event.getEntity() instanceof Player player && dances.of(player) != null)
			dances.leave(player);
	}

	/** Tells players near a dance once how to join it. */
	private void hint() {
		for (UUID id : dances.dancers()) {
			Player dancer = getServer().getPlayer(id);
			Dance dance = dancer == null ? null : dances.of(dancer);
			if (dance == null || dance.pair || !dance.loops())
				continue;
			for (Player other : dancer.getWorld().getNearbyPlayers(dancer.getLocation(), HINT_RANGE))
				if (other != dancer && dances.of(other) == null && other.canSee(dancer) && hinted.put(other.getUniqueId(), dance) != dance)
					other.sendActionBar(Component.text("Right-click " + dancer.getName() + " to join: " + Menus.name(dance.emote), NamedTextColor.AQUA));
		}
	}

	private static boolean near(Player player, Player other) {
		return player.getWorld() == other.getWorld() && player.canSee(other) && player.getLocation().distanceSquared(other.getLocation()) <= REACH * REACH
				&& player.hasLineOfSight(other);
	}

	private static void say(Player player, String text) {
		player.sendMessage(Component.text(text, NamedTextColor.GRAY));
	}

	@Override
	public List<String> onTabComplete(CommandSender sender, Command command, String label, String[] args) {
		Stream<String> names = Stream.empty();
		if (args.length == 1)
			names = command.getName().equals("dance") ? Stream.of("start", "join", "stop")
					: Stream.concat(getServer().getOnlinePlayers().stream().map(Player::getName), Stream.of("accept", "decline", "on", "off"));
		else if (args.length == 2 && command.getName().equals("together"))
			names = partners.all().keySet().stream();
		else if (args.length == 2 && args[0].equals("start"))
			names = Menus.dances().keySet().stream();
		else if (args.length == 2 && args[0].equals("join"))
			names = getServer().getOnlinePlayers().stream().map(Player::getName);
		String typed = args[args.length - 1].toLowerCase();
		return names.filter(n -> n.toLowerCase().startsWith(typed)).toList();
	}
}
