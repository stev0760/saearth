// Prints the instructions at given addresses to the script log, for local reading only
// (never commit the output: it is the game's code).
// Usage (headless): -postScript DumpListing.java <address> <count> [<address> <count> ...]
//@category SAEarth
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;

public class DumpListing extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        for (int i = 0; i + 1 < args.length; i += 2) {
            Address a = toAddr(Long.decode(args[i]));
            int n = Integer.parseInt(args[i + 1]);
            println("== " + a);
            for (ghidra.program.model.symbol.Reference r : getReferencesTo(a)) {
                println("   ref from " + r.getFromAddress() + " " + r.getReferenceType());
            }
            for (int k = 0; k < n; k++) {
                Instruction ins = getInstructionAt(a);
                if (ins == null) {
                    println(a + "  (no instruction)");
                    break;
                }
                Function f = getFunctionContaining(a);
                String fn = f == null ? "-" : f.getName(true);
                println(a + "  " + ins + "    [" + fn + "]" + (ins.getFlowType().isFlow() ? "  flow=" + ins.getFlowType() : ""));
                a = ins.getNext() == null ? null : ins.getNext().getAddress();
                if (a == null) break;
            }
        }
    }
}
