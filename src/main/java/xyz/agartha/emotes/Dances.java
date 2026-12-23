package xyz.agartha.emotes;

import com.zigythebird.playeranimcore.animation.Animation;
import io.github.kosmx.emotes.api.events.server.ServerEmoteAPI;
import io.github.kosmx.emotes.api.events.server.ServerEmoteEvents;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import org.bukkit.entity.Player;
import org.bukkit.plugin.Plugin;

/**
 * Who dances what. Follows the emotes players start by themselves as well, so that those can be joined too.
 *
 * <p>Emotecraft reports from its network thread; everything else here belongs to the server thread.
 */
final class Dances {
	private final Plugin plugin;
	private final Map<UUID, Dance> dancing = new HashMap<>();
	/** Players whose next report from Emotecraft is about something this class did. */
	private final Set<UUID> ours = ConcurrentHashMap.newKeySet();
	private final ServerEmoteEvents.EmotePlayEvent played = this::played;
	private final ServerEmoteEvents.EmoteStopEvent stopped = this::stopped;

	Dances(Plugin plugin) {
		this.plugin = plugin;
		ServerEmoteEvents.EMOTE_PLAY.register(played);
		ServerEmoteEvents.EMOTE_STOP_BY_USER.register(stopped);
	}

	void close() {
		ServerEmoteEvents.EMOTE_PLAY.unregister(played);
		ServerEmoteEvents.EMOTE_STOP_BY_USER.unregister(stopped);
	}

	Dance of(Player player) {
		Dance dance = dancing.get(player.getUniqueId());
		if (dance == null || !dance.over())
			return dance;
		dance.members.forEach(dancing::remove);
		return null;
	}

	Collection<UUID> dancers() {
		return List.copyOf(dancing.keySet());
	}

	void start(Player player, Animation emote) {
		enter(player, new Dance(emote, 0, false), emote);
	}

	void join(Player player, Dance dance) {
		enter(player, dance, dance.emote);
	}

	void startPair(Player first, Animation firstPart, Player second, Animation secondPart) {
		Dance dance = new Dance(firstPart, 0, true);
		enter(first, dance, firstPart);
		enter(second, dance, secondPart);
	}

	/** Takes a player out. A partner emote ends for both. */
	void leave(Player player) {
		Dance dance = forget(player.getUniqueId());
		quietly(player.getUniqueId(), null, 0);
		if (dance != null)
			endPair(dance);
	}

	private void enter(Player player, Dance dance, Animation part) {
		Dance before = forget(player.getUniqueId());
		if (before != null && before != dance)
			endPair(before);
		dance.members.add(player.getUniqueId());
		dancing.put(player.getUniqueId(), dance);
		quietly(player.getUniqueId(), part, dance.tick());
	}

	private Dance forget(UUID player) {
		Dance dance = dancing.remove(player);
		if (dance != null)
			dance.members.remove(player);
		return dance;
	}

	private void endPair(Dance dance) {
		if (!dance.pair)
			return;
		for (UUID other : new HashSet<>(dance.members)) {
			forget(other);
			quietly(other, null, 0);
		}
	}

	private void quietly(UUID player, Animation emote, float tick) {
		if (plugin.getServer().getPlayer(player) == null)
			return;
		ours.add(player);
		try {
			ServerEmoteAPI.playEmote(player, emote, tick, false);
		} finally {
			ours.remove(player);
		}
	}

	private void played(Animation emote, float tick, UUID player) {
		if (ours.contains(player))
			return;
		later(() -> {
			Dance before = forget(player);
			if (before != null)
				endPair(before);
			Dance dance = new Dance(emote, tick, false);
			dance.members.add(player);
			dancing.put(player, dance);
		});
	}

	private void stopped(UUID emote, UUID player) {
		if (ours.contains(player))
			return;
		later(() -> {
			Dance dance = forget(player);
			if (dance != null)
				endPair(dance);
		});
	}

	private void later(Runnable task) {
		if (plugin.isEnabled())
			plugin.getServer().getScheduler().runTask(plugin, task);
	}
}
