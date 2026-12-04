// Decompiles the functions at given addresses and lists their callers, into a text file
// under local/ for local reading only (never commit the output: it is the game's code).
// Usage (headless): -postScript Decompile.java <out file> <address> [<address> ...]
//@category SAEarth
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Reference;
import java.io.PrintWriter;

public class Decompile extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        DecompInterface d = new DecompInterface();
        d.openProgram(currentProgram);
        try (PrintWriter out = new PrintWriter(args[0], "UTF-8")) {
            for (int i = 1; i < args.length; i++) {
                Address a = toAddr(Long.decode(args[i]));
                Function f = getFunctionContaining(a);
                out.println("==== " + a + " " + (f == null ? "(no function)" : f.getName(true)));
                for (Reference r : getReferencesTo(a)) {
                    Function c = getFunctionContaining(r.getFromAddress());
                    out.println("  ref from " + r.getFromAddress() + " " + r.getReferenceType()
                                + " in " + (c == null ? "-" : c.getName(true) + " @" + c.getEntryPoint()));
                }
                if (f == null) continue;
                DecompileResults res = d.decompileFunction(f, 120, monitor);
                out.println(res.decompileCompleted() ? res.getDecompiledFunction().getC() : "(decompile failed: " + res.getErrorMessage() + ")");
            }
        }
        d.dispose();
    }
}
