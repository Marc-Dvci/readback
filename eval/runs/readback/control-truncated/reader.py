import struct
def read(data):
    def u16(o,l):
        return data[o:o+l*2].decode("utf-16le","ignore").split("\x00")[0]
    method=u16(0xa0f,40); inst=u16(0xc12,20)
    n=(len(data)-0x1800)//8
    sig=[struct.unpack_from("<d",data,0x1800+8*i)[0]/6900.0 for i in range(n)]
    step=0.004585
    rows=[[round(i*step,4),round(sig[i],4)] for i in range(n)]
    return {"fields":{"method":method,"instrument":inst},
            "tables":{"signal":{"columns":["time_min","value"],"rows":rows}},
            "spans":[[0x1800,0x1800+8*n,"signal"]]}
