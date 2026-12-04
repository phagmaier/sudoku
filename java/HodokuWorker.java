import generator.SudokuGenerator;
import generator.SudokuGeneratorFactory;
import java.lang.reflect.Field;
import java.util.EnumSet;
import java.util.Random;
import java.util.StringJoiner;
import solver.SudokuSolver;
import solver.SudokuSolverFactory;
import sudoku.Candidate;
import sudoku.ClipboardMode;
import sudoku.DifficultyType;
import sudoku.Options;
import sudoku.SolutionStep;
import sudoku.SolutionType;
import sudoku.StepConfig;
import sudoku.Sudoku2;

public final class HodokuWorker {
    private static final EnumSet<SolutionType> EXCLUDED = EnumSet.of(
            SolutionType.BRUTE_FORCE, SolutionType.TEMPLATE_SET, SolutionType.TEMPLATE_DEL);

    private static void loadProfile() {
        Options.resetAll();
        for (StepConfig step : Options.getInstance().solverSteps) {
            if (EXCLUDED.contains(step.getType())) {
                step.setEnabled(false);
            }
        }
    }

    public static void main(String[] args) {
        try {
            run(args);
            System.out.println("DONE");
        } catch (ReflectiveOperationException | RuntimeException failure) {
            failure.printStackTrace(System.err);
            System.exit(1);
        }
        System.exit(0);
    }

    private static void run(String[] args) throws ReflectiveOperationException {
        loadProfile();
        var techniques = new StringJoiner("\t", "T\t", "");
        for (SolutionType type : SolutionType.values()) {
            var config = type.getStepConfig();
            if (config != null && config.isEnabled()) {
                techniques.add(type.name());
            }
        }
        System.out.println(techniques);
        var solver = SudokuSolverFactory.getDefaultSolverInstance();
        switch (args[0]) {
            case "hint" -> {
                var grid = new Sudoku2();
                grid.setSudoku(args[1], false);
                String board = args[2];
                for (int cell = 0; cell < board.length(); cell++) {
                    int digit = board.charAt(cell) - '0';
                    if (digit != 0 && grid.getValue(cell) == 0) {
                        grid.setCell(cell / 9, cell % 9, digit, false);
                    }
                }
                hint(solver, grid, args.length > 3 ? args[3] : "");
            }
            case "rate" -> {
                var grid = new Sudoku2();
                grid.setSudoku(args[1], false);
                rate(solver, grid, null);
            }
            case "generate" -> {
                var tier = DifficultyType.valueOf(args[1]);
                int remaining = Integer.parseInt(args[2]);
                int attempts = Integer.parseInt(args[3]);
                long seed = Long.parseLong(args[4]);
                var generator = SudokuGeneratorFactory.getDefaultGeneratorInstance();
                seedGenerator(generator, seed);
                for (int attempt = 0; remaining > 0 && attempt < attempts; attempt++) {
                    if (rate(solver, generator.generateSudoku(false), tier)) {
                        remaining--;
                    }
                }
            }
            default -> throw new IllegalArgumentException(args[0]);
        }
    }

    private static void hint(SudokuSolver solver, Sudoku2 grid, String exclusions) {
        var single = solver.getHint(grid, true);
        if (single != null) {
            printStep(solver, grid, single);
            return;
        }
        SolutionStep step;
        while ((step = solver.getHint(grid, false)) != null
                && step.getType() != SolutionType.GIVE_UP && step.getType() != SolutionType.INCOMPLETE) {
            boolean allEliminationsHidden = !exclusions.isEmpty() && step.getCandidatesToDelete().stream()
                    .filter(candidate -> grid.isCandidate(candidate.getIndex(), candidate.getValue()))
                    .allMatch(candidate -> isExcluded(exclusions, candidate));
            if (!printStep(solver, grid, step) || !allEliminationsHidden) {
                return;
            }
        }
    }

    private static boolean isExcluded(String exclusions, Candidate candidate) {
        int start = 3 * candidate.getIndex();
        int mask = Integer.parseInt(exclusions, start, start + 3, 16);
        return (mask & (1 << (candidate.getValue() - 1))) != 0;
    }

    private static void seedGenerator(SudokuGenerator generator, long seed) throws ReflectiveOperationException {
        Field random = SudokuGenerator.class.getDeclaredField("rand");
        random.setAccessible(true);
        ((Random) random.get(generator)).setSeed(seed);
    }

    private static boolean rate(SudokuSolver solver, Sudoku2 givens, DifficultyType requested) {
        var solved = givens.clone();
        solver.setSudoku(solved);
        if (!solver.solve() || solver.getSteps().isEmpty()) {
            return false;
        }
        var tier = solver.getLevel().getType();
        if (requested != null && tier != requested) {
            return false;
        }
        System.out.printf("R\t%s\t%s\t%d\t%s%n", givens.getSudoku(ClipboardMode.CLUES_ONLY).replace('.', '0'),
                tier.name(), solver.getScore(), solved.getSudoku(ClipboardMode.VALUES_ONLY));
        for (SolutionStep step : solver.getSteps()) {
            printStep(solver, givens, step);
        }
        return true;
    }

    private static boolean printStep(SudokuSolver solver, Sudoku2 grid, SolutionStep step) {
        int[] before = grid.getValues().clone();
        var eliminations = new StringJoiner(",");
        for (Candidate candidate : step.getCandidatesToDelete().stream().distinct().toList()) {
            int cell = candidate.getIndex();
            int digit = candidate.getValue();
            if (grid.isCandidate(cell, digit)) {
                eliminations.add(cell + ":" + digit);
            }
        }
        solver.doStep(grid, step);
        var placements = new StringJoiner(",");
        for (int cell = 0; cell < before.length; cell++) {
            if (before[cell] != grid.getValue(cell)) {
                placements.add(cell + ":" + grid.getValue(cell));
            }
        }
        System.out.printf("S\t%s\t%s\t%s%n", step.getType().name(), placements, eliminations);
        return placements.length() == 0 && eliminations.length() != 0;
    }
}
