package xyz.agartha.emotes;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.zigythebird.playeranimcore.animation.Animation;
import com.zigythebird.playeranimcore.animation.keyframe.BoneAnimation;
import com.zigythebird.playeranimcore.animation.keyframe.Keyframe;
import io.github.kosmx.emotes.server.config.CommonConfig;
import io.github.kosmx.emotes.server.config.ConfigSerializer;
import io.github.kosmx.emotes.server.config.Serializer;
import io.github.kosmx.emotes.server.serializer.UniversalEmoteSerializer;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Runs our emotes through the real Emotecraft and compares what it makes of them with emotecraft.txt.
 *
 * <p>A difference means that Emotecraft reads emotes differently, or that the emotes changed. When the change is
 * wanted, run the tests with -PacceptChanges to write the file again and read its diff.
 */
class EmotecraftTest {
	private static final Path EXPECTED = Path.of("src/test/resources/emotecraft.txt");

	/** Emotecraft asks for its settings when it first reads an emote. A server has set them by then. */
	@BeforeAll
	static void settings(@TempDir Path folder) {
		Serializer.INSTANCE = new Serializer<>(new ConfigSerializer<>(CommonConfig::new, 1), CommonConfig.class, folder.resolve("emotecraft.json"));
	}

	@Test
	void readsOurEmotesAsBefore() throws Exception {
		List<String> lines = new ArrayList<>();
		try (Stream<Path> files = Files.list(Path.of("emotes"))) {
			for (Path file : files.filter(f -> f.toString().endsWith(".json")).sorted().toList())
				lines.addAll(describe(file));
		}
		if (Boolean.getBoolean("acceptChanges"))
			Files.write(EXPECTED, lines);
		assertEquals(String.join("\n", Files.readAllLines(EXPECTED)), String.join("\n", lines));
	}

	@Test
	void joinersStartInsideTheLoop() throws Exception {
		Animation emote = read(Path.of("emotes/agartha_russian_dance.json"));
		float back = emote.loopType().restartFromTick(null, emote);
		assertTrue(back > 0 && back < emote.length(), "loop starts at " + back);
		assertEquals(20, new Dance(emote, 20, false).tick(), 2);
		float turn = emote.length() - back;
		assertEquals(back + 10, new Dance(emote, emote.length() + 3 * turn + 10, false).tick(), 2);
		assertFalse(new Dance(emote, 100_000, false).over());
	}

	@Test
	void emotesThatPlayOnceEnd() throws Exception {
		Animation emote = read(Path.of("emotes/agartha_high_five_a.json"));
		assertFalse(new Dance(emote, 0, true).over());
		assertTrue(new Dance(emote, emote.length() + 5, true).over());
	}

	@Test
	void namesAreTheOnesInTheFiles() throws Exception {
		assertEquals("Russian Dance", Menus.name(read(Path.of("emotes/agartha_russian_dance.json"))));
	}

	private static Animation read(Path file) throws Exception {
		try (InputStream in = Files.newInputStream(file)) {
			return UniversalEmoteSerializer.readData(in, file.getFileName().toString()).values().iterator().next();
		}
	}

	private static List<String> describe(Path file) throws Exception {
		Animation emote = read(file);
		List<String> lines = new ArrayList<>();
		lines.add("%s: %s, %.2f ticks, back to %.2f".formatted(file.getFileName(), emote.uuid(), emote.length(),
				emote.loopType() == Animation.LoopType.PLAY_ONCE ? -1f : emote.loopType().restartFromTick(null, emote)));
		for (Map.Entry<String, BoneAnimation> bone : new TreeMap<>(emote.boneAnimations()).entrySet()) {
			BoneAnimation b = bone.getValue();
			lines.add("  " + bone.getKey() + " move " + sum(b.positionKeyFrames().xKeyframes()) + sum(b.positionKeyFrames().yKeyframes()) + sum(b.positionKeyFrames().zKeyframes())
					+ "turn " + sum(b.rotationKeyFrames().xKeyframes()) + sum(b.rotationKeyFrames().yKeyframes()) + sum(b.rotationKeyFrames().zKeyframes()) + "bend " + sum(b.bendKeyFrames()));
		}
		return lines;
	}

	/** Number of keys, their length and the size and sign of their values: enough to notice a changed axis, unit or key. */
	private static String sum(List<Keyframe> keys) throws ReflectiveOperationException {
		double time = 0, total = 0, size = 0;
		for (Keyframe key : keys) {
			// Emotecraft carries this class under a package name of its own, which may change.
			Object number = key.endValue().getFirst();
			double value = ((Number) number.getClass().getMethod("value").invoke(number)).doubleValue();
			time += key.length();
			total += value;
			size += Math.abs(value);
		}
		return String.format(Locale.ROOT, "%d/%.1f/%.2f/%.2f ", keys.size(), time, total, size);
	}
}
