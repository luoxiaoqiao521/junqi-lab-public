"""C3 hard-mask properties on generated openings. No local corpus is read."""

from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from c3_layout_calibration import Book, assert_distribution, prior, public_query, rank_support, smooth
from c3_layout_data import (Native, RANKS, SLOTS, build_native, family_key, matched_split,
                            reflected, rotated, source_components, template_key)


def synthetic_row(native):
    masks,stock=native.query([-1]*SLOTS)
    row=[-1]*SLOTS
    for rank, copies in enumerate(stock):
        empty=[slot for slot,mask in enumerate(masks) if row[slot]<0 and mask&(1<<rank)]
        for slot in empty[:copies]:
            row[slot]=rank
    native.query(row)
    return bytes(row)


class LayoutPriorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native=Native(build_native())
        cls.row=synthetic_row(cls.native)

    def test_out_of_support_mass_is_rejected(self):
        mask=(1<<3)|(1<<4)
        good=prior(mask,(1,)*RANKS)
        assert_distribution(mask,good)
        bad=list(good)
        bad[3]-=0.1
        bad[0]+=0.1
        with self.assertRaises(ValueError):
            assert_distribution(mask,bad)

    def test_a_feasible_rank_cannot_be_zeroed(self):
        masks,stock=self.native.query([-1]*SLOTS)
        for mask in masks:
            counts=[0]*RANKS
            first,*other=rank_support(mask)
            counts[first]=7
            base=prior(mask,stock)
            posterior=smooth(mask,counts,base,8)
            assert_distribution(mask,posterior)
            if other:
                bad=list(posterior)
                bad[first]+=bad[other[0]]
                bad[other[0]]=0.0
                with self.assertRaises(ValueError):
                    assert_distribution(mask,bad)

    def test_query_is_hard_filtered_with_fallback(self):
        mirror=reflected(self.row,self.native.mirror)
        book=Book([self.row,mirror])
        different=next(i for i in range(SLOTS) if self.row[i]!=mirror[i])
        shown,masks,stock=public_query(self.native,self.row,[different],1)
        matched=book.matches(masks)
        self.assertEqual(matched,1)
        inverted=Book([mirror])
        self.assertEqual(inverted.matches(masks),0)
        for slot,mask in enumerate(masks):
            if slot in shown:
                continue
            base=prior(mask,stock)
            marginal=smooth(mask,inverted.marginals[slot],base,8)
            assert_distribution(mask,marginal)
            self.assertEqual(smooth(mask,(0,)*RANKS,marginal,8),marginal)

    def test_mirror_groups_without_discarding_left_right(self):
        mirror=reflected(self.row,self.native.mirror)
        self.assertNotEqual(self.row,mirror)
        original=(self.row,self.row,mirror,self.row)
        transformed=tuple(reflected(row,self.native.mirror) for row in original[::-1])
        self.assertEqual(rotated(original),rotated(original[3:]+original[:3]))
        self.assertEqual(family_key(original,self.native.mirror),family_key(transformed,self.native.mirror))
        self.assertNotEqual(Book([self.row]).marginals,Book([mirror]).marginals)

    def test_source_groups_link_transitively(self):
        groups,_=source_components({0:{"src-01","src-03"},1:{"src-03","src-04"},2:{"src-02"}})
        self.assertEqual(groups,[("src-01","src-03","src-04"),("src-02",)])

    def test_split_purges_exact_and_mirrored_rows_within_the_fold(self):
        mirror=reflected(self.row,self.native.mirror)
        other=bytearray(self.row)
        a,b=next((i,j) for i in range(SLOTS) for j in range(i+1,SLOTS)
                 if other[i]>=3 and other[j]>=3 and other[i]!=other[j])
        other[a],other[b]=other[b],other[a]
        other=bytes(other)
        self.assertNotEqual(template_key(self.row,self.native.mirror),template_key(other,self.native.mirror))
        train,test,purged=matched_split([(self.row,mirror,other),(self.row,)], [0], [1], self.native.mirror)
        self.assertEqual((train,test,purged), ([(0,other)],[(1,self.row)],2))


if __name__=="__main__":
    unittest.main()
