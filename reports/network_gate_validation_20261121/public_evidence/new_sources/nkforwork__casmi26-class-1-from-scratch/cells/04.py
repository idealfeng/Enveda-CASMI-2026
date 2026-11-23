%%writefile experiments/library/cosine.cpp
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <tuple>
#include <vector>

struct Match {
    double weight;
    std::int64_t query;
    std::int64_t reference;
};

// Arrays contain peaks sorted by m/z and square-root intensities with unit L2 norm.
extern "C" void score_window(const double *qm, const double *qi, std::int64_t nq,
        const double *rm, const double *ri, const std::int64_t *offsets,
        const std::int64_t *rows, std::int64_t count, double tolerance, double *scores, std::int64_t *counts) {
    std::vector<Match> pairs;
    std::vector<char> used_q(nq), used_r;
    for (std::int64_t k = 0; k < count; ++k) {
        const auto start = offsets[rows[k]], stop = offsets[rows[k] + 1];
        pairs.clear();
        std::int64_t lo = start;
        for (std::int64_t q = 0; q < nq; ++q) {
            while (lo < stop && rm[lo] < qm[q] - tolerance) ++lo;
            for (auto r = lo; r < stop && rm[r] <= qm[q] + tolerance; ++r)
                pairs.push_back({qi[q] * ri[r], q, r - start});
        }
        std::sort(pairs.begin(), pairs.end(), [](const Match &a, const Match &b) {
            if (a.weight != b.weight) return a.weight > b.weight;
            return std::tie(a.query, a.reference) < std::tie(b.query, b.reference);
        });
        std::fill(used_q.begin(), used_q.end(), 0);
        used_r.assign(stop-start, 0);
        double sum = 0;
        counts[k] = 0;
        for (const auto &p : pairs) {
            if (used_q[p.query] || used_r[p.reference]) continue;
            used_q[p.query] = used_r[p.reference] = 1;
            sum += p.weight;
            ++counts[k];
        }
        scores[k] = std::min(1.0, sum);
    }
}
