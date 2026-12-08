"""Create byte-frozen standalone research variants from a local Grandmaster v3."""
import math


EXTENSION = '''
    def _v4_camp_outlets(self, world, node, rank):
        # Camps are road-only. Friendly occupancy, protected camps and locked
        # headquarters do not provide practical exits for the moving piece.
        outlets = 0.0
        for target in self.road[node]:
            if self.kind[target] == 2:
                continue
            occupant = world[target]
            if occupant < 0:
                outlets += 1.0
            elif tok_owner(occupant) & 1 != self.team and self.kind[target] != 1:
                outlets += sum(p for r,p in self.belief.get(occupant, ()) if self.combat[rank][r] == 1)
        return outlets

    def _v4_return_targets(self, flags):
        result = {}
        for hq, home, weight in flags:
            if self.board[hq] < 0 or tok_owner(self.board[hq]) != home:
                continue
            for mouth in self.hq_mouths[hq]:
                occupant = self.board[mouth]
                if occupant >= 0 and (tok_owner(occupant) & 1) == self.team:
                    continue
                direct = (occupant >= 0 and self.kind[mouth] != 2 and self.dom[occupant] & MOVABLE_MASK)
                sources = self._attackers_of_square(mouth,self.board,1-self.team)
                probability = max((sum(p for r,p in self.belief.get(self.board[n],())
                                       if (r == ENGINEER if eng else r >= BOMB))
                                   for n,eng in sources.items()),default=0.0)
                if direct or probability >= .35:
                    previous = self._attackers_of_square(mouth,self.board,self.team,self.seat)
                    result.setdefault(home,[]).append((mouth,weight if direct else .65*weight,previous))
        return result

    def _v4_return_gain(self, world, origin, landing, rank, next_actor, return_targets):
        if landing >= 120 or origin//30 == landing//30 or self.kind[landing] == 2:
            return 0.0
        gain = 0.0
        for target,weight,previous in return_targets.get(landing//30, ()):
            if target == landing or (origin in previous and (not previous[origin] or rank == ENGINEER)):
                continue
            victim = world[target]
            if victim >= 0:
                # When an attacker is already at the mouth, a route available
                # on our next turn cannot count as timely cover through an
                # intervening partner or opponent.
                if (tok_owner(victim) & 1) == self.team or next_actor != self.seat:
                    continue
                viable = sum(p for r,p in self.belief.get(victim,()) if self.combat[rank][r] in (1,3))
                if viable < .5:
                    continue
            paths = self._attackers_of_square(target,world,self.team,self.seat)
            if landing in paths and (not paths[landing] or rank == ENGINEER):
                gain = max(gain,weight)
        return gain

'''


def replace_once(source, old, new):
    if source.count(old)!=1:
        raise ValueError("frozen Grandmaster v3 anchor changed")
    return source.replace(old,new,1)


def render(source, prior, mode):
    weights = {n:tuple(round(math.log(w),7) for w in row)
               for n,row in zip(prior["slots"],prior["weights"],strict=True)}
    source = replace_once(source,"class GrandmasterV3:",f"""V4_PRIOR = {weights!r}
V4_MODE = {mode}


class GrandmasterV3:""")
    source = replace_once(source,"                    row[r] = math.exp(lw)",
                          """                    if V4_MODE & 1:
                        lw += V4_PRIOR[tok % 30][r]
                    row[r] = math.exp(lw)""")
    source = replace_once(source,"    def choose(self, turn, use_clock=True):",EXTENSION+
                          "    def choose(self, turn, use_clock=True):")
    source = replace_once(source,"        canon_legal = sorted",
                          "        return_targets = self._v4_return_targets(friendly_flags) if V4_MODE & 4 else {}\n\n"
                          "        canon_legal = sorted")
    source = replace_once(source,"                if world[b] == u:\n                    cr, fp",
                          """                if world[b] == u:
                    if V4_MODE & 2 and entering_camp and self.eff_val[rank] >= 4:
                        doors = self._v4_camp_outlets(world,b,rank)
                        counter_pen_total += w_tot * (2.4 - 1.2*min(2.0,doors))
                    if return_targets and a//30 != b//30:
                        def_gain_total += w_tot * 2.6 * self._v4_return_gain(
                            world,a,b,rank,next_actor,return_targets)
                    cr, fp""")
    return '"""Grandmaster v4 research variant with a frozen aggregated layout prior and dynamic mobility."""\n'+source
