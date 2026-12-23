package xyz.agartha.emotes;

import com.google.gson.JsonElement;
import com.zigythebird.playeranimcore.animation.Animation;
import com.zigythebird.playeranimcore.animation.ExtraAnimationData;
import io.github.kosmx.emotes.server.serializer.UniversalEmoteSerializer;
import io.papermc.paper.dialog.Dialog;
import io.papermc.paper.registry.data.dialog.ActionButton;
import io.papermc.paper.registry.data.dialog.DialogBase;
import io.papermc.paper.registry.data.dialog.action.DialogAction;
import io.papermc.paper.registry.data.dialog.body.DialogBody;
import io.papermc.paper.registry.data.dialog.type.DialogType;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.TranslatableComponent;
import net.kyori.adventure.text.event.ClickEvent;
import net.kyori.adventure.text.serializer.gson.GsonComponentSerializer;
import net.kyori.adventure.text.serializer.plain.PlainTextComponentSerializer;
import org.bukkit.entity.Player;

/** The screens. They need no mod, because the server sends them. */
final class Menus {
	private Menus() {}

	/** The emotes of the server that repeat, by name. */
	static Map<String, Animation> dances() {
		Map<String, Animation> result = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
		for (Animation emote : UniversalEmoteSerializer.getLoadedEmotes())
			if (emote.loopType() != Animation.LoopType.PLAY_ONCE && emote.loopType() != Animation.LoopType.HOLD_ON_LAST_FRAME)
				result.putIfAbsent(name(emote), emote);
		return result;
	}

	/** The name as its author wrote it. Emotecraft's own emotes only have a translation key, so theirs is made from the key. */
	static String name(Animation emote) {
		Object raw = emote.data().getRaw(ExtraAnimationData.NAME_KEY);
		if (raw == null)
			return "an emote";
		String text = raw.toString();
		if (raw instanceof JsonElement || text.startsWith("{") || text.startsWith("[") || text.startsWith("\"")) {
			try {
				Component name = GsonComponentSerializer.gson().deserialize(text);
				text = name instanceof TranslatableComponent translated ? title(translated.key()) : PlainTextComponentSerializer.plainText().serialize(name);
			} catch (RuntimeException e) {
				return text;
			}
		}
		return text.isBlank() ? "an emote" : text.strip();
	}

	private static String title(String key) {
		String[] parts = key.split("\\.");
		StringBuilder result = new StringBuilder();
		for (String word : parts[Math.max(0, parts.length - (key.endsWith(".name") ? 2 : 1))].split("_"))
			if (!word.isEmpty())
				result.append(result.isEmpty() ? "" : " ").append(Character.toUpperCase(word.charAt(0))).append(word.substring(1));
		return result.toString();
	}

	static void showDances(Player player) {
		List<ActionButton> buttons = new ArrayList<>();
		for (String name : dances().keySet())
			buttons.add(button(name, "/dance start " + name));
		show(player, "Dance", "Others can right-click you to join in time. Move to stop.", buttons, 3);
	}

	static void showPartners(Player player, Player partner, Collection<String> names) {
		List<ActionButton> buttons = new ArrayList<>();
		for (String name : names)
			buttons.add(button(name, "/together " + partner.getName() + " " + name));
		show(player, "Together with " + partner.getName(), "They are asked first.", buttons, 2);
	}

	static void showPlayers(Player player, Collection<? extends Player> near) {
		List<ActionButton> buttons = new ArrayList<>();
		for (Player other : near)
			buttons.add(button(other.getName(), "/together " + other.getName()));
		show(player, "Together", "Who do you want to ask?", buttons, 2);
	}

	private static ActionButton button(String label, String command) {
		return ActionButton.builder(Component.text(label)).width(120).action(DialogAction.staticAction(ClickEvent.runCommand(command))).build();
	}

	private static void show(Player player, String title, String text, List<ActionButton> buttons, int columns) {
		ActionButton close = ActionButton.builder(Component.text("Close")).width(120).build();
		player.showDialog(Dialog.create(factory -> factory.empty()
				.base(DialogBase.builder(Component.text(title)).body(List.of(DialogBody.plainMessage(Component.text(text)))).build())
				.type(DialogType.multiAction(buttons, close, columns))));
	}
}
