package xyz.agartha.emotes;

import com.zigythebird.playeranimcore.animation.Animation;
import java.util.LinkedHashSet;
import java.util.Set;
import java.util.UUID;

/** One emote that one or more players do in time. It ends when its last member stops. */
final class Dance {
	final Animation emote;
	final boolean pair;
	final Set<UUID> members = new LinkedHashSet<>();
	private final long started;

	/** @param tick how far into the emote it already is, in ticks */
	Dance(Animation emote, float tick, boolean pair) {
		this.emote = emote;
		this.pair = pair;
		started = System.nanoTime() - (long) (tick * 50_000_000L);
	}

	boolean loops() {
		return emote.loopType() != Animation.LoopType.PLAY_ONCE && emote.loopType() != Animation.LoopType.HOLD_ON_LAST_FRAME;
	}

	boolean over() {
		return !loops() && elapsed() > emote.length();
	}

	/** Where a player who starts now has to begin to be in time with the others, in ticks. */
	float tick() {
		float elapsed = elapsed();
		if (!loops() || elapsed <= emote.length())
			return elapsed;
		float back = emote.loopType().restartFromTick(null, emote);
		return back + (elapsed - back) % Math.max(1, emote.length() - back);
	}

	private float elapsed() {
		return (System.nanoTime() - started) / 50_000_000f;
	}
}
