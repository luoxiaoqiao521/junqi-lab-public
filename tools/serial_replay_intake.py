"""Read .jqh replay files and hash games independently of board orientation (used by chain_h_*.py)."""
import hashlib
import struct

QH_RANK={1:10,2:9,3:8,4:7,5:6,6:5,7:4,8:3,9:0,10:11,11:1,12:2}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def hashes(board, moves):
    def orient(x,y,form):
        if form&4: x=16-x
        for _ in range(form&3): x,y=16-y,x
        return 17*y+x
    if any(not 0<=q<=16 for move in moves for q in move):
        raise ValueError("coordinate")
    encoded=[tuple(sorted((orient(x,y,i),rank) for (x,y),rank in board.items())) for i in range(8)]
    family=min(encoded)
    path=min(tuple((orient(x,y,i),orient(xx,yy,i)) for x,y,xx,yy in moves)
             for i,value in enumerate(encoded) if value==family)
    return digest(repr(family).encode("ascii")),digest(repr((family,path)).encode("ascii"))


def jqh(raw):
    if len(raw) not in (5368,5384) or raw[:8]!=bytes.fromhex("474cea03ce07c602"):
        raise ValueError("envelope")
    data=raw[:101]+bytes(((raw[i]^0x13)-raw[i-1])&255 for i in range(101,5368))
    count=struct.unpack_from("<I",data,200)[0]
    if not 0<count<=1002 or 204+4*count>4212:
        raise ValueError("move_count")
    try:
        board={(i%17,i//17):QH_RANK[val%100] for i,val in enumerate(struct.unpack_from("<289i",data,4212)) if val}
    except KeyError as exc:
        raise ValueError("rank_code") from exc
    if len(board)!=100:
        raise ValueError("starting_population")
    rows=list(struct.iter_unpack("<4B",data[204:204+4*count]))
    return board,rows
