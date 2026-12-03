// Lists the places in a Ghidra program that may put a car in a lane, and decompiles the
// functions that hold them into a local folder for reading. Never commit that folder: the
// decompiled text is derived from the game (docs/research/left-hand-traffic.md).
//   1. float and double constants of the lane math (lane width 5.4, its half and inverse,
//      1/16/5.4 from CCarPathLink::OneWayLaneOffset) in memory, and every reference to them;
//   2. the same bit patterns as instruction immediates;
//   3. instructions whose memory operand has the displacement of CVehicle's autopilot lane
//      bytes (m_nCurrentLane 0x3B7, m_nNextLane 0x3B8; plugin-sdk VALIDATE_OFFSET).
// Usage (headless): -postScript LaneCensus.java <out dir> [extra function addresses...]
//@category SAEarth
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.lang.OperandType;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;
import ghidra.program.model.mem.Memory;
import ghidra.program.model.mem.MemoryBlock;
import ghidra.program.model.scalar.Scalar;
import ghidra.program.model.symbol.Reference;
import java.io.PrintWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.TreeSet;

public class LaneCensus extends GhidraScript {
    private final Map<String, byte[]> patterns = new LinkedHashMap<>();
    private final TreeMap<Address, List<String>> hitsByFunction = new TreeMap<>();
    private final TreeSet<Address> functions = new TreeSet<>();

    private static byte[] le32(int v) {
        return new byte[] {(byte) v, (byte) (v >> 8), (byte) (v >> 16), (byte) (v >> 24)};
    }

    private static byte[] le64(long v) {
        byte[] b = new byte[8];
        for (int i = 0; i < 8; i++) b[i] = (byte) (v >> (8 * i));
        return b;
    }

    private void addFloat(String label, float f) {
        patterns.put(label + " f32 " + f, le32(Float.floatToIntBits(f)));
    }

    private void addDouble(String label, double d) {
        patterns.put(label + " f64 " + d, le64(Double.doubleToLongBits(d)));
    }

    private void hit(Address at, String what) {
        Function f = getFunctionContaining(at);
        Address key = f == null ? at : f.getEntryPoint();
        if (f != null) functions.add(key);
        hitsByFunction.computeIfAbsent(key, k -> new ArrayList<>()).add(at + "  " + what);
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        Path out = Paths.get(args[0]);
        Files.createDirectories(out.resolve("decomp"));
        addFloat("lane width", 5.4f);
        addFloat("half lane width", 2.7f);
        addFloat("1/lane width", 1.0f / 5.4f);
        addFloat("1/16/lane width", 1.0f / 16.0f / 5.4f);
        addFloat("1/16/lane width (literal)", 0.011574074f);
        addDouble("lane width", 5.4);
        addDouble("1/16/lane width", 1.0 / 16.0 / 5.4);

        Memory mem = currentProgram.getMemory();
        PrintWriter log = new PrintWriter(Files.newBufferedWriter(out.resolve("census.txt")));
        log.println("# Lane census of " + currentProgram.getName() + " (" + currentProgram.getExecutableSHA256() + ")");
        for (Map.Entry<String, byte[]> e : patterns.entrySet()) {
            for (MemoryBlock b : mem.getBlocks()) {
                if (!b.isInitialized()) continue;
                Address cur = b.getStart();
                while (cur != null && cur.compareTo(b.getEnd()) <= 0) {
                    Address found = mem.findBytes(cur, b.getEnd(), e.getValue(), null, true, monitor);
                    if (found == null) break;
                    Reference[] refs = getReferencesTo(found);
                    log.println(String.format("constant %s at %s in %s: %d references", e.getKey(), found, b.getName(), refs.length));
                    for (Reference r : refs) {
                        hit(r.getFromAddress(), "reads " + e.getKey() + " at " + found);
                    }
                    cur = found.add(1);
                }
            }
        }
        long laneCur = 0x3B7L, laneNext = 0x3B8L;
        InstructionIterator it = currentProgram.getListing().getInstructions(true);
        while (it.hasNext() && !monitor.isCancelled()) {
            Instruction ins = it.next();
            for (int op = 0; op < ins.getNumOperands(); op++) {
                int type = ins.getOperandType(op);
                for (Object o : ins.getOpObjects(op)) {
                    if (!(o instanceof Scalar)) continue;
                    long v = ((Scalar) o).getUnsignedValue();
                    if ((type & OperandType.DYNAMIC) != 0) {
                        if (v == laneCur) hit(ins.getAddress(), "autopilot m_nCurrentLane: " + ins);
                        if (v == laneNext) hit(ins.getAddress(), "autopilot m_nNextLane: " + ins);
                    } else {
                        for (Map.Entry<String, byte[]> e : patterns.entrySet()) {
                            byte[] p = e.getValue();
                            if (p.length != 4) continue;
                            long bits = (p[0] & 0xFFL) | (p[1] & 0xFFL) << 8 | (p[2] & 0xFFL) << 16 | (p[3] & 0xFFL) << 24;
                            if (v == bits) hit(ins.getAddress(), "immediate " + e.getKey() + ": " + ins);
                        }
                    }
                }
            }
        }
        for (int i = 1; i < args.length; i++) functions.add(toAddr(Long.decode(args[i])));

        log.println();
        log.println("# Hits by function");
        for (Map.Entry<Address, List<String>> e : hitsByFunction.entrySet()) {
            Function f = getFunctionAt(e.getKey());
            log.println((f == null ? "(no function) " + e.getKey() : f.getName(true) + " @ " + e.getKey()) + "  [" + e.getValue().size() + "]");
            for (String s : e.getValue()) log.println("    " + s);
        }

        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        int ok = 0;
        for (Address a : functions) {
            Function f = getFunctionAt(a);
            if (f == null) continue;
            DecompileResults r = ifc.decompileFunction(f, 180, monitor);
            String name = f.getName(true).replaceAll("[^A-Za-z0-9_]+", "_");
            Path file = out.resolve("decomp").resolve(String.format("%08X_%s.c", a.getOffset(), name));
            if (r.decompileCompleted()) {
                Files.writeString(file, r.getDecompiledFunction().getC());
                ok++;
            } else {
                Files.writeString(file, "// decompile failed: " + r.getErrorMessage() + "\n");
            }
        }
        ifc.dispose();
        log.println();
        log.println("# Decompiled " + ok + " of " + functions.size() + " functions into decomp/");
        log.close();
        println("lane census: " + hitsByFunction.size() + " functions with hits, " + ok + " decompiled -> " + out);
    }
}
