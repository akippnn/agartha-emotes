package xyz.agartha.emotes;

import com.zigythebird.playeranimcore.animation.Animation;
import io.github.kosmx.emotes.server.serializer.UniversalEmoteSerializer;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.logging.Level;
import org.bukkit.configuration.ConfigurationSection;
import org.bukkit.plugin.java.JavaPlugin;

/** The partner emotes of config.yml. Their files stay out of Emotecraft's own folder, so half a high five is never offered on its own. */
final class Partners {
	/** @param apart distance between the two players in blocks */
	record Pair(String name, Animation first, Animation second, double apart) {}

	private final Map<String, Pair> pairs = new LinkedHashMap<>();

	Partners(JavaPlugin plugin) {
		Path folder = plugin.getDataFolder().toPath().resolve("partners");
		ConfigurationSection section = plugin.getConfig().getConfigurationSection("partners");
		if (section == null)
			return;
		for (String name : section.getKeys(false)) {
			try {
				Animation first = read(plugin, folder, section.getString(name + ".first"));
				String other = section.getString(name + ".second");
				pairs.put(name, new Pair(name, first, other == null ? first : read(plugin, folder, other), section.getDouble(name + ".apart", 1.5)));
			} catch (Exception e) {
				plugin.getLogger().log(Level.WARNING, "Cannot load the partner emote " + name, e);
			}
		}
	}

	Map<String, Pair> all() {
		return pairs;
	}

	/** Reads a file of the partners folder, or the one that comes with the plugin when there is none. */
	private static Animation read(JavaPlugin plugin, Path folder, String name) throws Exception {
		if (name == null || name.contains("..") || name.contains("/"))
			throw new IOException("bad file name: " + name);
		Path own = folder.resolve(name);
		try (InputStream in = Files.exists(own) ? Files.newInputStream(own) : plugin.getResource("partners/" + name)) {
			if (in == null)
				throw new IOException("no such file: " + own);
			return UniversalEmoteSerializer.readData(in, name).values().iterator().next();
		}
	}
}
